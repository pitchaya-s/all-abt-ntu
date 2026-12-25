"""Interactive setup and local tool-selection commands."""

import asyncio
import sys
from typing import NamedTuple

from all_abt_ntu.shared.browser import chromium_installed
from all_abt_ntu.shared.modules import run_module

from ..config import (
    BUILT_IN_PROFILES,
    ConfigError,
    ToolProfile,
    config_path,
    load_config,
    notice,
    save_config,
    tool_profile,
)
from .reviewed import UNRECORDED_TOOLS, record_review, reviewed_tools

FAMILY_LABELS = {
    "careeraxis": "CareerAxis",
    "drntu": "DR-NTU",
    "faculty": "Faculty",
    "inplace": "InPlace",
    "intranet": "Student Intranet",
    "library": "Library",
    "mazemap": "MazeMap",
    "microsoft": "Microsoft sign-in",
    "news": "NTU News",
    "ntulearn": "NTULearn",
    "omnibus": "NTU Omnibus",
    "onestop": "One Stop @ SAC",
    "outlook": "Outlook",
    "service": "Campus services",
    "stars": "STARS",
}


# Sign-in tools are not chosen on their own. They are on while a service that
# signs in through them has a tool on.
SIGN_IN_FAMILIES = {
    "microsoft": frozenset({"inplace", "intranet", "onestop", "outlook"})
}
SIGN_IN_TOOLS = {
    "microsoft": frozenset(
        {
            "library_search_exam_papers",
            "library_read_exam_paper",
            "library_download_exam_paper",
            "library_get_facility_schedule",
        }
    )
}


def family_of(name: str) -> str:
    return name.split("_", 1)[0]


def sign_in_note(family: str) -> str:
    dependents = [
        FAMILY_LABELS.get(name, name) for name in sorted(SIGN_IN_FAMILIES[family])
    ]
    if family == "microsoft":
        dependents += ["Library exam paper", "Library facility schedule"]
    *others, last = dependents
    services = f"{', '.join(others)} or {last}" if others else last
    return f"{FAMILY_LABELS.get(family, family)} tools are on whenever any {services} tool is on."


def tool_families(names: list[str]) -> dict[str, set[str]]:
    """The families a person chooses from; sign-in tools are left out."""
    families: dict[str, set[str]] = {}
    for name in names:
        if family_of(name) not in SIGN_IN_FAMILIES:
            families.setdefault(family_of(name), set()).add(name)
    return families


def registered_tools(catalogue: str):
    """Every tool of the public or the personal catalogue."""
    from all_abt_ntu.server import create_server

    async def discover():
        server = create_server(catalogue)
        try:
            return await server.list_tools()
        finally:
            await server.ntu_application.close()

    return asyncio.run(discover())


def tool_names(catalogue: str) -> list[str]:
    return sorted(tool.name for tool in registered_tools(catalogue))


def ensure_chromium() -> None:
    if chromium_installed():
        print("Playwright Chromium is already installed.")
        return
    while True:
        answer = (
            input("Personal profiles need Playwright Chromium. Install it now? [Y/n] ")
            .strip()
            .lower()
        )
        if answer in ("", "y", "yes"):
            break
        if answer in ("n", "no"):
            print(
                "Skipped Chromium. Install it before starting a personal profile; rerun setup to retry."
            )
            return
        print("Enter y or n.")
    print("Installing Playwright Chromium for the personal profile...", flush=True)
    try:
        result = run_module("playwright", "install", "chromium", check=False)
    except OSError as error:
        raise ConfigError(
            f"Could not start the Chromium installer: {error}. Your tool choices were saved; rerun setup to retry."
        ) from error
    if result.returncode or not chromium_installed():
        raise ConfigError(
            "Chromium installation failed or the browser is unavailable. Your tool choices were saved; rerun setup to retry."
        )
    print("Playwright Chromium is ready.")


def changes_data(tool) -> bool:
    return not tool.annotations or tool.annotations.read_only_hint is not True


def chosen_on(tools: dict[str, str], name: str) -> bool:
    """Whether the choices leave a tool on; its own entry goes before its family's."""
    return tools.get(name, tools.get(family_of(name), "on")) == "on"


def unreviewed_tools(profile: ToolProfile, names) -> set[str]:
    """Personal tools added since the person last reviewed the catalogue.

    They stay off until accepted with `ntu update`, chosen in setup, or enabled
    by name, so a new release cannot add account actions unnoticed.
    """
    if profile.access == "public":
        return set()
    recorded = reviewed_tools(profile.name)
    reviewed = UNRECORDED_TOOLS if recorded is None else recorded
    return {
        name
        for name in names
        if name not in reviewed
        and name not in profile.tools
        and family_of(name) not in SIGN_IN_FAMILIES
    }


def profile_option(config: dict, profile: ToolProfile) -> str:
    """What a suggested command needs in order to act on `profile`."""
    default = config.get("default_profile", "public")
    return "" if profile.name == default else f" --profile {profile.name}"


def waiting_message(config: dict, profile: ToolProfile, unreviewed: set[str]) -> str:
    return (
        f"{len(unreviewed)} new tool(s) are off until you review them. "
        f"Run `ntu update{profile_option(config, profile)}`."
    )


def name_unused_choices(profile: ToolProfile, names) -> None:
    """Say which choices do nothing, since a mistyped "off" leaves its tool on."""
    known = {*names, *map(family_of, names)} - {*SIGN_IN_FAMILIES}
    known -= {name for name in names if family_of(name) in SIGN_IN_FAMILIES}
    for name in sorted(profile.tools.keys() - known):
        notice(
            f"profiles.{profile.name}.tools.{name} in {config_path()} does nothing: this "
            "profile has no such tool or family to choose."
        )


def effective_disabled(profile: ToolProfile, registered) -> set[str]:
    names = [tool.name for tool in registered]
    disabled = {name for name in names if not chosen_on(profile.tools, name)}
    disabled |= unreviewed_tools(profile, names)
    writes = set()
    if profile.access == "read":
        writes = {tool.name for tool in registered if changes_data(tool)}
    disabled |= writes
    for family, services in SIGN_IN_FAMILIES.items():
        members = {name for name in names if family_of(name) == family}
        # Choices never apply to them; read access still does.
        disabled -= members - writes
        if all(
            name in disabled
            for name in names
            if family_of(name) in services or name in SIGN_IN_TOOLS.get(family, ())
        ):
            disabled |= members
    return disabled


def prepare_upload_directory() -> None:
    from all_abt_ntu.services.onestop.attachments import upload_directory
    from all_abt_ntu.services.onestop.models import OneStopError

    try:
        directory = upload_directory()
    except OneStopError as error:
        raise ConfigError(
            f"Tool choices were saved, but the upload directory is unavailable: {error}"
        ) from error
    print(f"One Stop upload directory: {directory}")


def tool_label(tool, new: bool = False) -> str:
    summary = (tool.description or "").split(". ")[0].strip().rstrip(".")
    return (
        tool.name
        + (" (new)" if new else "")
        + (" [can change data or save files]" if changes_data(tool) else "")
        + (f": {summary[:90]}" if summary else "")
    )


def family_style():
    """The look of the family and tool lists in setup and the update review."""
    import questionary

    return questionary.Style(
        [
            ("selected", "noreverse fg:ansigreen bold"),
            ("text", "fg:#a0a0a0"),
            ("highlighted", "noreverse fg:#a0a0a0"),
            ("pointer", "fg:ansicyan"),
        ]
    )


class _Opened(NamedTuple):
    """The family that → was pressed on, and the families checked at that moment."""

    family: str
    checked: list[str]


def _end_on_key(question, key, answer):
    """Let `key` end a checkbox prompt, returning answer(control) and clearing it."""
    from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
    from questionary.prompts.common import InquirerControl

    bindings = KeyBindings()

    @bindings.add(key, eager=True)
    def _(event):
        control = next(
            window.content
            for window in event.app.layout.find_all_windows()
            if isinstance(window.content, InquirerControl)
        )
        event.app.erase_when_done = True
        event.app.exit(result=answer(control))

    application = question.application
    application.key_bindings = merge_key_bindings([application.key_bindings, bindings])
    return question


def choose_tools(families, catalogue, tools, unreviewed, style):
    """Ask which families to enable, where → on a family chooses its tools.

    Returns the checked families, or None if cancelled, and for every family
    the tools to turn on when it is checked.
    """
    import questionary
    from prompt_toolkit.keys import Keys

    checked: set[str] = set()
    chosen: dict[str, set[str]] = {}
    for family, members in families.items():
        # New tools start off until chosen, so a family made only of new tools
        # starts unchecked. Checking a family with none on turns all of them on.
        on = {
            name
            for name in members
            if name not in unreviewed and chosen_on(tools, name)
        }
        if on:
            checked.add(family)
        chosen[family] = on if on else set(members)

    def title(family):
        members = families[family]
        notes = []
        if chosen[family] < members:
            notes.append(f"{len(chosen[family])} of {len(members)} tools")
        new = members & unreviewed
        if new:
            notes.append("new" if new == members else f"{len(new)} new")
        label = FAMILY_LABELS.get(family, family)
        return label + (f" ({', '.join(notes)})" if notes else "")

    described = {tool.name: tool for tool in catalogue}
    pointer = None
    while True:
        answer = _end_on_key(
            questionary.checkbox(
                "Choose tool families",
                instruction="(space to toggle, → to pick tools, enter to confirm)",
                choices=[
                    questionary.Choice(
                        title(family), value=family, checked=family in checked
                    )
                    for family in sorted(families)
                ],
                initial_choice=pointer,
                style=style,
            ),
            Keys.Right,
            lambda control: _Opened(
                control.get_pointed_at().value, list(control.selected_options)
            ),
        ).unsafe_ask()
        if not isinstance(answer, _Opened):
            return answer, chosen
        family = pointer = answer.family
        checked = set(answer.checked)
        question = questionary.checkbox(
            f"{FAMILY_LABELS.get(family, family)} tools",
            instruction="(space to toggle, enter or ← to go back)",
            choices=[
                questionary.Choice(
                    tool_label(described[name], name in unreviewed),
                    value=name,
                    checked=name in chosen[family],
                )
                for name in sorted(families[family])
            ],
            style=style,
        )
        question.application.erase_when_done = True
        picked = _end_on_key(
            question, Keys.Left, lambda control: list(control.selected_options)
        ).unsafe_ask()
        if picked is None:
            return None, chosen
        # Unchecking every tool unchecks the family, which keeps its tools on
        # for when it is checked again.
        chosen[family] = set(picked) or set(families[family])
        if picked:
            checked.add(family)
        else:
            checked.discard(family)


def apply_choices(tools, families, selected, chosen) -> None:
    """Record exactly what the family and tool lists showed, for those families."""
    for family, members in families.items():
        for name in (family, *members):
            tools.pop(name, None)
        if family in selected:
            tools.update(dict.fromkeys(sorted(members - chosen[family]), "off"))
        else:
            tools[family] = "off"


def save_profile(config: dict, profile: ToolProfile) -> str:
    """Save the choices of a profile, keeping what another version added to it."""
    saved = config["profiles"].setdefault(profile.name, {"access": profile.access})
    saved["tools"] = dict(sorted(profile.tools.items()))
    return str(save_config(config))


def setup(profile_override: str | None = None) -> bool:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ConfigError(
            "Setup requires an interactive terminal. Use tools enable/disable for scripts."
        )
    import questionary

    config = load_config()
    current = tool_profile(config, profile_override, create=True)
    name = current.name
    neutral_style = questionary.Style(
        [
            (name, "fg:default noreverse")
            for name in (
                "qmark",
                "answer",
                "pointer",
                "selected",
                "highlighted",
                "text",
            )
        ]
    )
    built_in = name in BUILT_IN_PROFILES
    print("All About NTU setup" + ("" if built_in else f" for the profile {name}"))
    access = questionary.select(
        "Which tools would you like to use?",
        choices=[
            questionary.Choice("Public information", value="public"),
            questionary.Choice("Public and personal tools, read-only", value="read"),
            questionary.Choice("Public and personal tools", value="full"),
        ],
        default=current.access,
        style=neutral_style,
    ).unsafe_ask()
    if access is None:
        raise ConfigError("Setup cancelled; configuration was not changed.")
    if built_in:
        name = "public" if access == "public" else "personal"
        config["default_profile"] = name
    # Nothing is new to a person who has not used this profile before.
    first = name not in config["profiles"] and reviewed_tools(name) is None
    profile = tool_profile(config, name, create=True)._replace(access=access)
    catalogue = registered_tools(profile.catalogue)
    names = sorted(tool.name for tool in catalogue)
    families = tool_families(names)
    unreviewed = set() if first else unreviewed_tools(profile, names)
    if access == "read":
        print("Tools that can change data or save files stay off, even if chosen here.")
    selected, chosen = choose_tools(
        families, catalogue, profile.tools, unreviewed, family_style()
    )
    if selected is None:
        raise ConfigError("Setup cancelled; configuration was not changed.")
    apply_choices(profile.tools, families, selected, chosen)
    config["profiles"].setdefault(name, {})["access"] = access
    path = save_profile(config, profile)
    if access != "public":
        # Choosing families here reviews every tool in the current catalogue.
        record_review(name, names)
    print(
        f"Saved {len(selected)} enabled families for {name} to {path}. Restart the server to apply."
    )
    enabled = set(names) - effective_disabled(profile, catalogue)
    if "onestop_upload_attachment" in enabled:
        prepare_upload_directory()
    if access != "public":
        ensure_chromium()
    if access != "public" and enabled.difference(tool_names("public")):
        from all_abt_ntu.shared.credentials import credential_status

        status = credential_status()
        if status["credential_error"]:
            print(
                f"Could not check saved NTU credentials: {status['credential_error']}",
                file=sys.stderr,
            )
            return False
        if status["credentials_configured"]:
            print("NTU credentials are already saved in the OS keyring.")
            return False
        return bool(
            questionary.confirm(
                "Set up NTU account credentials now? You can also run auth save later.",
                default=True,
            ).unsafe_ask()
        )
    return False


def tools_command(
    action: str,
    names: list[str],
    profile_override: str | None,
    *,
    all_tools: bool = False,
) -> None:
    config = load_config()
    profile = tool_profile(config, profile_override)
    catalogue = registered_tools(profile.catalogue)
    available = sorted(tool.name for tool in catalogue)
    families = tool_families(available)
    if action == "list":
        disabled = effective_disabled(profile, catalogue)
        unreviewed = unreviewed_tools(profile, available)
        name_unused_choices(profile, available)
        print(f"Profile: {profile.name} ({profile.access} access)")
        if all_tools:
            for name in available:
                print(
                    f"[{' ' if name in disabled else 'x'}] {name}"
                    + (" (new)" if name in unreviewed else "")
                )
        else:
            for family, members in sorted(families.items()):
                count = len(members - disabled)
                state = " " if count == 0 else "x" if count == len(members) else "~"
                new = len(members & unreviewed)
                print(
                    f"[{state}] {family} ({FAMILY_LABELS.get(family, family)}; {count}/{len(members)} tools"
                    + (f"; {new} new" if new else "")
                    + ")"
                )
        for family in SIGN_IN_FAMILIES:
            if any(family_of(name) == family for name in available):
                print(sign_in_note(family))
        if unreviewed:
            print(waiting_message(config, profile, unreviewed))
        return
    for name in names:
        if family_of(name) in SIGN_IN_FAMILIES:
            raise ConfigError(
                f"{name} is not chosen separately. {sign_in_note(family_of(name))}"
            )
    unknown = sorted(set(names) - set(available) - set(families))
    if unknown:
        raise ConfigError(
            f"Tool not available in profile {profile.name}: {', '.join(unknown)}"
        )
    word = "on" if action == "enable" else "off"
    chosen = set(names)
    for family in chosen & set(families):
        chosen |= families[family]
        for member in families[family]:
            profile.tools.pop(member, None)
    profile.tools.update(dict.fromkeys(names, word))
    if action == "enable":
        # Naming a family accepts its new tools too.
        accepted = chosen & unreviewed_tools(profile, available)
        profile.tools.update(dict.fromkeys(accepted, word))
    path = save_profile(config, profile)
    print(
        f"Updated {len(set(names))} selection(s) in {path}. Restart the server to apply."
    )
    if action == "enable" and "onestop_upload_attachment" in chosen:
        prepare_upload_directory()


def review_new_tools(profile_override: str | None = None) -> None:
    """Ask which tools added since the last review should be enabled."""
    config = load_config()
    profile = tool_profile(config, profile_override)
    if profile.access == "public":
        print(
            f"The {profile.name} profile offers only public tools; nothing to review."
        )
        return
    registered = registered_tools(profile.catalogue)
    names = sorted(tool.name for tool in registered)
    unreviewed = unreviewed_tools(profile, names)
    offered = sorted(
        name for name in unreviewed if chosen_on(profile.tools, family_of(name))
    )
    if not offered:
        print("No new tools to review.")
    elif not sys.stdin.isatty() or not sys.stdout.isatty():
        print(f"{len(offered)} new tool(s) stay off until you choose:")
        for name in offered:
            print(f"  {name}")
        option = profile_option(config, profile)
        print(
            f"Run `ntu update{option}` in a terminal to choose, "
            f"or `ntu mcp{option} tools enable <name>`."
        )
        return
    else:
        # The families that have new tools, in the same lists as setup.
        families = {
            family: members
            for family, members in tool_families(names).items()
            if members & set(offered)
        }
        print(
            f"This version adds {len(offered)} new tool(s). They stay off unless "
            "you turn them on; press → on a family to choose its tools."
        )
        selected, chosen = choose_tools(
            families, registered, profile.tools, unreviewed, family_style()
        )
        if selected is None:
            raise ConfigError("Review cancelled; new tools stay off.")
        apply_choices(profile.tools, families, selected, chosen)
        accepted = [
            name
            for name in offered
            if family_of(name) in selected and name in chosen[family_of(name)]
        ]
        print(
            f"Enabled {len(accepted)} of {len(offered)} new tool(s). "
            "Change this later with `ntu mcp setup` or `ntu mcp tools enable`."
        )
    skipped = len(unreviewed) - len(offered)
    if skipped:
        print(f"{skipped} new tool(s) belong to families you disabled and stay off.")
    path = save_profile(config, profile)
    record_review(profile.name, names)
    print(f"Saved to {path}. Restart the MCP server to apply.")
