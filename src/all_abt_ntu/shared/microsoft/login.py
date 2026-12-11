"""Browser sign-in for NTU services that redirect to Microsoft."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Collection
from contextlib import AsyncExitStack, asynccontextmanager, nullcontext
import logging
import re
import time
from typing import TYPE_CHECKING, Literal, NamedTuple
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from ..credentials import Credentials
from ..errors import OperationError, describe_failure
from .profile import MicrosoftProfile, MicrosoftProfileError

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Locator, Page


_TIMEOUT_MS = 30_000
# Seconds for the flow to reach the service or a challenge, and then for the
# person to answer that challenge.
_REACH_SECONDS = 60
# How long a saved sign-in has to reach the service without anyone signing in.
_RESUME_SECONDS = 15
_CHALLENGE_SECONDS = 180
# The address and password fields of Microsoft and of NTU, and the account picker.
_ASKS = (
    'input[name="loginfmt"]:visible, input[name="passwd"]:visible, '
    "#userNameInput:visible, #passwordInput:visible, #otherTile:visible"
)
_MICROSOFT = "login.microsoftonline.com"
_FEDERATION = "loginfs.ntu.edu.sg"
_IDENTITY_HOSTS = {_MICROSOFT, _FEDERATION}


class AccountChoice(NamedTuple):
    """A service's own sign-in page, on its own host, with a button that leads to Microsoft."""

    host: str
    button: str


AUTHENTICATOR_APPROVAL = "Microsoft Authenticator approval"
SIGN_IN_HINT = (
    "Start sign-in with microsoft_auth_start over MCP, "
    "or run `ntu auth microsoft login` in a terminal."
)
_MATCH_NUMBER = re.compile(r"[0-9]{1,2}")
_CHALLENGES = (
    (re.compile(r"\bcaptcha\b", re.I), "CAPTCHA verification"),
    (
        re.compile(
            r"approve (?:the )?sign[ -]in|approve a request|"
            r"(?:open|check) (?:your|the) (?:microsoft )?authenticator app|"
            r"enter (?:the|this) number",
            re.I,
        ),
        AUTHENTICATOR_APPROVAL,
    ),
    (
        re.compile(r"verification code|enter (?:the|your) code", re.I),
        "Verification code entry",
    ),
    (
        re.compile(
            r"verify your identity|choose (?:a |another )?verification method|"
            r"authenticator|multi.factor|security info|more information required|"
            r"keep your account secure|scan (?:the|this) qr code",
            re.I,
        ),
        "Interactive verification",
    ),
)
_REJECTED = re.compile(
    r"password (?:is )?incorrect|incorrect password|account.*locked|"
    r"too many.*attempts|sign.in.*blocked|username may be incorrect",
    re.I,
)


class MicrosoftLoginError(OperationError):
    """A safe failure from the browser sign-in flow."""


class MicrosoftInteractionRequired(MicrosoftLoginError):
    """The sign-in has reached a challenge that needs the user."""

    def __init__(self, message: str, *, method: str | None = None) -> None:
        super().__init__(message)
        self.method = method


class MicrosoftAuthStatus(BaseModel):
    """Sign-in state that can be reported to a local MCP client."""

    state: Literal["signed_out", "signing_in", "approval_required", "signed_in"]
    method: str | None = None
    approval_number: str | None = Field(
        default=None,
        description="The number Microsoft shows for the person to enter in Authenticator.",
    )
    prompt: str | None = Field(
        default=None,
        description="What to tell the person while Microsoft waits for their approval.",
    )
    next_step: str | None = Field(
        default=None,
        description="What the assistant does next while the approval is pending.",
    )
    error: str | None = None
    remembered: bool = False


APPROVAL_NEXT_STEP = (
    "Give the user the prompt now and end your turn; they may not see it while "
    "you are still calling tools. Call microsoft_auth_status after they say they "
    f"have approved. The request expires about {_CHALLENGE_SECONDS // 60} minutes "
    "after it appeared."
)


def approval_prompt(number: str | None) -> str:
    """Words for the person who has to approve the sign-in on their phone."""
    if number is None:
        return "Approve this sign-in request in Microsoft Authenticator."
    return f"Enter {number} in Microsoft Authenticator to approve this sign-in."


def _https_host(url: str) -> str | None:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme == "https"
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
        ):
            return parsed.hostname
    except ValueError:
        return None
    return None


async def _check_form(page: Page, field: Locator, expected_host: str) -> None:
    if expected_host not in _IDENTITY_HOSTS or _https_host(page.url) != expected_host:
        raise MicrosoftLoginError("The sign-in page changed before submission.")
    form = await field.evaluate(
        """input => input.form && ({
            action: input.getAttribute('formaction') ? input.formAction : input.form.action,
            method: input.getAttribute('formmethod') ? input.formMethod : input.form.method
        })"""
    )
    if (
        not form
        or form["method"] != "post"
        or _https_host(form["action"]) != expected_host
    ):
        raise MicrosoftLoginError(
            "The identity provider returned an unexpected sign-in form."
        )


async def _approval_number(page: Page, body: str) -> str | None:
    number = page.locator("#idRichContext_DisplaySign")
    if await number.is_visible():
        value = (await number.inner_text(timeout=1000)).strip()
        if _MATCH_NUMBER.fullmatch(value):
            return value
    candidates = {
        line.strip()
        for line in body.splitlines()
        if _MATCH_NUMBER.fullmatch(line.strip())
    }
    return candidates.pop() if len(candidates) == 1 else None


@asynccontextmanager
async def microsoft_browser(
    *, headless: bool, profile: MicrosoftProfile | None = None
) -> AsyncIterator[BrowserContext]:
    """Open an isolated browser context for sign-in and close it on exit."""
    try:
        from playwright.async_api import Error as BrowserError, async_playwright
    except ImportError:
        raise MicrosoftLoginError(
            "Microsoft sign-in requires the personal extra and Playwright Chromium."
        ) from None

    try:
        with profile.own() if profile is not None else nullcontext():
            async with AsyncExitStack() as browser_resources:
                try:
                    playwright = await browser_resources.enter_async_context(
                        async_playwright()
                    )
                    if profile is not None:
                        profile.prepare()
                        context = await playwright.chromium.launch_persistent_context(
                            user_data_dir=profile.directory,
                            headless=headless,
                            locale="en-US",
                            ignore_default_args=[
                                "--password-store=basic",
                                "--use-mock-keychain",
                            ],
                        )
                        browser_resources.push_async_callback(context.close)
                    else:
                        browser = await playwright.chromium.launch(headless=headless)
                        browser_resources.push_async_callback(browser.close)
                        context = await browser.new_context(locale="en-US")
                except BrowserError as error:
                    logging.getLogger(__name__).warning(
                        "Microsoft Chromium startup failed with %s",
                        describe_failure(error),
                    )
                    if "Executable doesn't exist at" in str(error):
                        raise MicrosoftLoginError(
                            "Microsoft sign-in needs the Chromium build for this Playwright installation. "
                            "Run `python -m playwright install chromium` in the environment that runs `ntu`."
                        ) from None
                    raise MicrosoftLoginError(
                        "Chromium could not start for Microsoft sign-in. Check the server log."
                    ) from None
                yield context
    except (MicrosoftLoginError, MicrosoftProfileError):
        raise
    except Exception as error:
        # Browser errors may contain sign-in URLs, form details or tokens.
        logging.getLogger(__name__).warning(
            "Microsoft browser failed with %s", describe_failure(error)
        )
        raise MicrosoftLoginError(
            "The Microsoft browser sign-in failed or timed out."
        ) from None


async def sign_in(
    page: Page,
    credentials: Credentials,
    *,
    entry_url: str,
    service_hosts: Collection[str],
    signed_in: Callable[[Page], Awaitable[bool]],
    allow_interaction: bool = False,
    on_challenge: Callable[[str, str | None], None] | None = None,
    remember: bool = False,
    resume_only: bool = False,
    choice: AccountChoice | None = None,
) -> None:
    """Follow a service's sign-in flow in the supplied browser page.

    With a choice, the service's own sign-in page is also expected; its button is
    pressed once, and nothing else on that page is touched.
    """
    if _https_host(entry_url) not in service_hosts:
        raise MicrosoftLoginError("The sign-in entry URL has an unexpected host.")
    await page.goto(entry_url, wait_until="domcontentloaded", timeout=_TIMEOUT_MS)
    deadline = time.monotonic() + (_RESUME_SECONDS if resume_only else _REACH_SECONDS)
    username_sent = password_sent = challenged = chosen = False
    asked = 0

    while time.monotonic() < deadline:
        host = _https_host(page.url)
        if host in service_hosts:
            if await signed_in(page) and _https_host(page.url) in service_hosts:
                return
            # The service is loading. Every call of a new session waits here.
            await page.wait_for_timeout(100)
            continue
        if choice is not None and host == choice.host:
            button = page.get_by_role("button", name=choice.button, exact=True)
            if not chosen and await button.count() and _https_host(page.url) == host:
                await button.first.click()
                chosen = True
            # The page passes the browser on to Microsoft, or back to the service.
            await page.wait_for_timeout(250)
            continue
        if host is None or host not in _IDENTITY_HOSTS:
            raise MicrosoftLoginError("The login reached an unexpected host.")

        body = await page.locator("body").inner_text(timeout=5000)
        if _https_host(page.url) != host:
            continue
        method = next(
            (label for pattern, label in _CHALLENGES if pattern.search(body)), None
        )
        if method is not None:
            if resume_only or not allow_interaction:
                raise MicrosoftInteractionRequired(
                    f"{method} is required. {SIGN_IN_HINT}", method=method
                )
            if not challenged:
                # The person gets the whole window from when the challenge appears.
                challenged = True
                deadline = time.monotonic() + _CHALLENGE_SECONDS
            if on_challenge is not None:
                number = (
                    await _approval_number(page, body)
                    if method == AUTHENTICATOR_APPROVAL
                    else None
                )
                if _https_host(page.url) == host:
                    on_challenge(method, number)
            await page.wait_for_timeout(500)
            continue
        if resume_only:
            # A page that asks for the account or its password goes no further by
            # itself, so the rest of the wait would change nothing.
            asked = asked + 1 if await page.locator(_ASKS).count() else 0
            if asked >= 3:
                break
            await page.wait_for_timeout(500)
            continue
        if (username_sent or password_sent) and _REJECTED.search(body):
            raise MicrosoftLoginError("Microsoft or NTU rejected the account sign-in.")

        if host == _FEDERATION:
            email = page.locator("#userNameInput:visible")
            password = page.locator("#passwordInput:visible")
            next_button = submit = page.locator("#submitButton:visible")
        else:
            email = page.locator('input[name="loginfmt"]:visible')
            password = page.locator('input[name="passwd"]:visible')
            next_button = page.get_by_role("button", name="Next", exact=True)
            submit = page.get_by_role("button", name="Sign in", exact=True)

        if host == _FEDERATION and not password_sent and await password.count():
            await _check_form(page, email, host)
            await _check_form(page, password, host)
            await email.fill(credentials.email)
            await password.fill(credentials.password)
            password_sent = True
            await _check_form(page, password, host)
            await _check_form(page, submit, host)
            await submit.click()
        elif not username_sent and await email.count():
            await _check_form(page, email, host)
            await email.fill(credentials.email)
            username_sent = True
            await _check_form(page, email, host)
            await _check_form(page, next_button, host)
            await next_button.click()
        elif not password_sent and await password.count():
            await submit.wait_for(state="visible", timeout=_TIMEOUT_MS)
            await _check_form(page, password, host)
            await password.fill(credentials.password)
            password_sent = True
            await _check_form(page, password, host)
            await _check_form(page, submit, host)
            await submit.click()
        elif (
            host == _MICROSOFT
            and not username_sent
            and await page.locator("#otherTile:visible").count()
        ):
            # A saved profile opens on the account picker; ask for the address field.
            await page.locator("#otherTile").click()
        elif "Stay signed in?" in body and host == _MICROSOFT:
            if remember:
                stay = page.get_by_role("button", name="Yes", exact=True)
                if await stay.is_visible():
                    await _check_form(page, stay, host)
                    await stay.click()
            elif await page.locator("#idBtn_Back:visible").count():
                await page.locator("#idBtn_Back").click()
        await page.wait_for_timeout(500)

    if resume_only:
        raise MicrosoftInteractionRequired(
            f"The saved Microsoft sign-in needs to be renewed. {SIGN_IN_HINT}"
        )
    raise MicrosoftLoginError(
        "Microsoft sign-in did not reach the service before it timed out."
    )
