"""Interactive setup and local tool-selection commands."""

import asyncio
import subprocess
import sys

from all_abt_ntu.shared.browser import chromium_installed

from ..config import ConfigError, load_config, save_config

FAMILY_LABELS = {
    "careeraxis": "CareerAxis",
    "drntu": "DR-NTU",
    "faculty": "Faculty",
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


# Families that shipped before new tools needed a review. A configuration
# without tools.known treats everything outside them as new. Never add to this.
_ORIGINAL_FAMILIES = frozenset(
    {
        "careeraxis",
        "drntu",
        "faculty",
        "library",
        "mazemap",
        "microsoft",
        "news",
        "ntulearn",
        "omnibus",
        "onestop",
        "outlook",
        "service",
        "stars",
    }
)


# Sign-in tools are not chosen on their own. They are on while a service that
# signs in through them has a tool on.
SIGN_IN_FAMILIES = {"microsoft": frozenset({"outlook"})}


def family_of(name: str) -> str:
    return name.split("_", 1)[0]


def sign_in_note(family: str) -> str:
    services = " or ".join(
        FAMILY_LABELS.get(name, name) for name in sorted(SIGN_IN_FAMILIES[family])
    )
    return f"{FAMILY_LABELS.get(family, family)} tools are on whenever any {services} tool is on."


def tool_families(names: list[str]) -> dict[str, set[str]]:
    """The families a person chooses from; sign-in tools are left out."""
    families: dict[str, set[str]] = {}
    for name in names:
        if family_of(name) not in SIGN_IN_FAMILIES:
            families.setdefault(family_of(name), set()).add(name)
    return families


def registered_tools(profile: str):
    from all_abt_ntu.server import create_server

    async def discover():
        server = create_server(profile)
        try:
            return await server.list_tools()
        finally:
            await server.ntu_application.close()

    return asyncio.run(discover())


def tool_names(profile: str) -> list[str]:
    return sorted(tool.name for tool in registered_tools(profile))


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
        result = subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"], check=False
        )
    except OSError as error:
        raise ConfigError(
            f"Could not start the Chromium installer: {error}. Your tool choices were saved; rerun setup to retry."
        ) from error
    if result.returncode or not chromium_installed():
        raise ConfigError(
            "Chromium installation failed or the browser is unavailable. Your tool choices were saved; rerun setup to retry."
        )
    print("Playwright Chromium is ready.")


def unreviewed_tools(config: dict, profile: str, names) -> set[str]:
    """Personal-profile tools added since the person last reviewed the catalogue.

    They stay off until accepted with `ntu update`, chosen in setup, or enabled
    by name, so a new release cannot add account actions unnoticed.
    """
    if profile != "personal":
        return set()
    tools = config["tools"]
    known = tools.get("known")
    decided = set(tools["enabled"]) | set(tools["disabled"])
    return {
        name
        for name in names
        if name not in decided
        and family_of(name) not in SIGN_IN_FAMILIES
        and (
            name not in known
            if known is not None
            else family_of(name) not in _ORIGINAL_FAMILIES
        )
    }


def effective_disabled(config: dict, profile: str, registered=None) -> set[str]:
    tools = config["tools"]
    enabled = set(tools["enabled"])
    disabled = set(tools["disabled"])
    disabled_families = set(tools["families"]["disabled"])
    if not disabled_families and profile != "personal":
        return disabled
    names = (
        tool_names(profile)
        if registered is None
        else [tool.name for tool in registered]
    )
    disabled.update(
        name
        for name in names
        if family_of(name) in disabled_families and name not in enabled
    )
    disabled.update(unreviewed_tools(config, profile, names))
    writes = set()
    if profile == "personal" and not tools.get("write", True):
        available = registered_tools(profile) if registered is None else registered
        writes = {
            tool.name
            for tool in available
            if not tool.annotations or tool.annotations.read_only_hint is not True
        }
    disabled |= writes
    for family, services in SIGN_IN_FAMILIES.items():
        members = {name for name in names if family_of(name) == family}
        # Saved choices never apply to them; tools.write still does.
        disabled -= members - writes
        if all(name in disabled for name in names if family_of(name) in services):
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


def setup(profile_override: str | None = None) -> bool:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ConfigError(
            "Setup requires an interactive terminal. Use tools enable/disable for scripts."
        )
    import questionary

    config = load_config()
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
    family_style = questionary.Style(
        [
            ("selected", "noreverse fg:ansigreen bold"),
            ("text", "fg:#a0a0a0"),
            ("highlighted", "noreverse fg:#a0a0a0"),
            ("pointer", "fg:ansicyan"),
        ]
    )
    print("All About NTU setup")
    profile = questionary.select(
        "Which tools would you like to use?",
        choices=[
            questionary.Choice("Public information", value="public"),
            questionary.Choice("Public and personal tools", value="personal"),
        ],
        default="public"
        if (profile_override or config["profile"]) == "public"
        else "personal",
        style=neutral_style,
    ).unsafe_ask()
    if profile is None:
        raise ConfigError("Setup cancelled; configuration was not changed.")
    names = tool_names(profile)
    families = tool_families(names)
    tools = config["tools"]
    disabled_families = set(tools["families"]["disabled"])
    previously_disabled = set(disabled_families)
    unreviewed = unreviewed_tools(config, profile, names)
    selected = questionary.checkbox(
        "Choose tool families",
        instruction="(arrows to move, space to toggle, enter to confirm)",
        choices=[
            questionary.Choice(
                FAMILY_LABELS.get(name, name)
                + (" (new)" if families[name] <= unreviewed else ""),
                value=name,
                # A family made only of new tools starts unchecked.
                checked=name not in disabled_families
                and not families[name] <= unreviewed,
            )
            for name in sorted(families)
        ],
        style=family_style,
    ).unsafe_ask()
    if selected is None:
        raise ConfigError("Setup cancelled; configuration was not changed.")
    disabled_families.difference_update(families)
    disabled_families.update(set(families) - set(selected))
    enabled_families = set(tools["families"]["enabled"])
    enabled_families.difference_update(families)
    enabled_families.update(selected)
    enabled_tools = set(tools["enabled"])
    disabled_tools = set(tools["disabled"])
    for family in set(selected) & previously_disabled:
        disabled_tools.difference_update(families[family])
    for family in set(families) - set(selected):
        enabled_tools.difference_update(families[family])
    tools["enabled"] = sorted(enabled_tools)
    tools["disabled"] = sorted(disabled_tools)
    tools["families"] = {
        "enabled": sorted(enabled_families),
        "disabled": sorted(disabled_families),
    }
    if profile == "personal":
        # Choosing families here reviews every tool in the current catalogue.
        tools["known"] = names
    config["profile"] = profile
    path = save_config(config)
    print(
        f"Saved {len(selected)} enabled families for {profile} to {path}. Restart the server to apply."
    )
    enabled = set(names) - effective_disabled(config, profile)
    if "onestop_upload_attachment" in enabled:
        prepare_upload_directory()
    if profile != "public":
        ensure_chromium()
    if profile != "public" and enabled.difference(tool_names("public")):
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
    profile = profile_override or config["profile"]
    available = tool_names(profile)
    families = tool_families(available)
    disabled = effective_disabled(config, profile)
    if action == "list":
        unreviewed = unreviewed_tools(config, profile, available)
        print(f"Profile: {profile}")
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
            print(
                f"{len(unreviewed)} new tool(s) are off until you review them. Run `ntu update`."
            )
        return
    for name in names:
        if family_of(name) in SIGN_IN_FAMILIES:
            raise ConfigError(
                f"{name} is not chosen separately. {sign_in_note(family_of(name))}"
            )
    unknown = sorted(set(names) - set(available) - set(families))
    if unknown:
        raise ConfigError(
            f"Tool not available in profile {profile}: {', '.join(unknown)}"
        )
    tools = config["tools"]
    disabled = set(tools["disabled"])
    enabled = set(tools["enabled"])
    disabled_families = set(tools["families"]["disabled"])
    enabled_families = set(tools["families"]["enabled"])
    family_names = set(names) & set(families)
    individual_names = set(names) - family_names
    if action == "enable":
        expanded = individual_names | set().union(
            *(families[name] for name in family_names)
        )
        disabled_families.difference_update(family_names)
        enabled_families.update(family_names)
        disabled.difference_update(expanded)
        enabled.update(expanded)
    else:
        expanded = individual_names | set().union(
            *(families[name] for name in family_names)
        )
        disabled_families.update(family_names)
        enabled_families.difference_update(family_names)
        disabled.update(expanded)
        enabled.difference_update(expanded)
    tools["enabled"], tools["disabled"] = sorted(enabled), sorted(disabled)
    tools["families"] = {
        "enabled": sorted(enabled_families),
        "disabled": sorted(disabled_families),
    }
    path = save_config(config)
    print(
        f"Updated {len(set(names))} selection(s) in {path}. Restart the server to apply."
    )
    if action == "enable" and "onestop_upload_attachment" in expanded:
        prepare_upload_directory()


def review_new_tools(profile_override: str | None = None) -> None:
    """Ask which tools added since the last review should be enabled."""
    config = load_config()
    profile = profile_override or config["profile"]
    if profile != "personal":
        print("The public profile enables every public tool; nothing to review.")
        return
    registered = registered_tools(profile)
    names = sorted(tool.name for tool in registered)
    tools = config["tools"]
    disabled_families = set(tools["families"]["disabled"])
    unreviewed = unreviewed_tools(config, profile, names)
    offered = sorted(
        name for name in unreviewed if name.split("_", 1)[0] not in disabled_families
    )
    if not offered:
        print("No new tools to review.")
    elif not sys.stdin.isatty() or not sys.stdout.isatty():
        print(f"{len(offered)} new tool(s) stay off until you choose:")
        for name in offered:
            print(f"  {name}")
        print(
            "Run `ntu update` in a terminal to choose, or `ntu mcp tools enable <name>`."
        )
        return
    else:
        import questionary

        descriptions = {tool.name: tool for tool in registered}

        def label(name: str) -> str:
            tool = descriptions[name]
            summary = (tool.description or "").split(". ")[0].strip().rstrip(".")
            changes = (
                not tool.annotations or tool.annotations.read_only_hint is not True
            )
            return (
                name
                + (" [can change data or save files]" if changes else "")
                + (f": {summary[:90]}" if summary else "")
            )

        accepted = questionary.checkbox(
            "This version adds new tools. Choose the ones to enable",
            instruction="(space to toggle, enter to confirm; unchecked tools stay off)",
            choices=[questionary.Choice(label(name), value=name) for name in offered],
        ).unsafe_ask()
        if accepted is None:
            raise ConfigError("Review cancelled; new tools stay off.")
        declined = set(offered) - set(accepted)
        tools["disabled"] = sorted(set(tools["disabled"]) | declined)
        print(
            f"Enabled {len(accepted)} of {len(offered)} new tool(s). "
            "Change this later with `ntu mcp tools enable` or `disable`."
        )
    skipped = len(unreviewed) - len(offered)
    if skipped:
        print(f"{skipped} new tool(s) belong to families you disabled and stay off.")
    tools["known"] = names
    path = save_config(config)
    print(f"Saved to {path}. Restart the MCP server to apply.")
