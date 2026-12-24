"""Manage tasks through the signed-in Microsoft To Do workspace."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

from .controls import named, notice, unique_control, wait_visible
from ..models import OutlookItemResult, OutlookWorkspace
from .session import OutlookError
from .workspace import open_area, require_area, snapshot, task_lists

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


async def _open_list(page: Page, list_name: str | None) -> None:
    await open_area(page, "tasks")
    if list_name is not None:
        lists = task_lists(page)
        target = await unique_control(
            named(lists, list_name, "link", "button", "treeitem", "option").or_(
                named(
                    lists,
                    re.compile(
                        rf"^{re.escape(list_name)}, \d+ tasks?(?:, Selected)?$", re.I
                    ),
                    "option",
                )
            ),
            "the requested task list",
        )
        active = page.locator(
            ':is([aria-current]:not([aria-current="false"]), '
            '[aria-selected="true"], [aria-pressed="true"])'
        )
        selected = target.and_(active.or_(active.locator("*")))
        opened = selected.or_(named(page, list_name, "heading"))
        if not await opened.first.is_visible():
            await target.click(timeout=8000)
            if not await wait_visible(opened, timeout=8000):
                raise OutlookError("Outlook did not open the requested task list.")
            # The list opens before its tasks are drawn.
            label = await target.get_attribute("aria-label") or ""
            if re.search(r", [1-9]\d* tasks?\b", label):
                await wait_visible(page.get_by_role("row"), timeout=5000)
    require_area(page, "tasks")


def _task(page: Page, title: str) -> Locator:
    grid_title = named(
        page,
        re.compile(
            rf"^Title {re.escape(title)}(?:\. Use the space or enter key to enter edit mode"
            r"\. To open details press Alt\+I\. Title)?$",
            re.I,
        ),
        "gridcell",
    )
    task_items = page.locator(
        ':is([role="listitem"], [role="option"], [data-testid="task-item"]) button,'
        ' :is([role="listitem"], [role="option"], [data-testid="task-item"]) [role="button"],'
        ' [aria-label^="Task " i], [aria-label^="Completed task " i], [aria-label^="Task," i]'
    )
    card_title = named(
        page,
        re.compile(rf"^(?:(?:Completed )?Task[,\s:]+)?{re.escape(title)}$", re.I),
        "button",
    ).and_(task_items)
    return grid_title.or_(card_title)


async def _expand_completed(page: Page) -> None:
    collapsed = named(page, re.compile(r"^Completed\b", re.I), "button").and_(
        page.locator('[aria-expanded="false"]')
    )
    if await collapsed.count() == 1:
        require_area(page, "tasks")
        await collapsed.click(timeout=8000)


async def _task_target(page: Page, title: str) -> Locator:
    task = _task(page, title)
    if not await task.first.is_visible():
        await _expand_completed(page)
    return await unique_control(task, "the requested task")


async def list_tasks(page: Page, list_name: str | None) -> OutlookWorkspace:
    await _open_list(page, list_name)
    return await snapshot(page, "tasks")


async def create_task(
    page: Page, title: str, list_name: str | None
) -> OutlookItemResult:
    await _open_list(page, list_name)
    task = _task(page, title)
    existing = await task.count()
    entry = await unique_control(
        named(page, re.compile(r"^Add a task(?: to .+)?$", re.I), "textbox").or_(
            page.get_by_placeholder("Add a task", exact=True)
        ),
        "the Add a task field",
    )
    await entry.fill(title, timeout=8000)
    require_area(page, "tasks")
    await entry.press("Enter", timeout=8000)
    created = await wait_visible(task.nth(existing))
    return OutlookItemResult(
        name=title, outcome="created" if created else "unconfirmed"
    )


async def _details(page: Page, title: str, target: Locator) -> Locator:
    require_area(page, "tasks")
    if await target.get_attribute("role") == "gridcell":
        details = page.get_by_role("complementary").filter(
            has=page.get_by_text(title, exact=True)
        )
        if not await details.first.is_visible():
            await target.click(timeout=8000)
            await target.press("Alt+i", timeout=8000)
    else:
        await target.click(timeout=8000)
        label = re.compile(rf"^Details for task[,\s:]+{re.escape(title)}$", re.I)
        details = named(page, label, "region", "dialog", "complementary").or_(
            page.get_by_label(label)
        )
    return await unique_control(details, "the selected task's details")


async def rename_task(
    page: Page, title: str, new_title: str, list_name: str | None
) -> OutlookItemResult:
    await _open_list(page, list_name)
    target = await _task_target(page, title)
    replacement = _task(page, new_title)
    prior = await replacement.count()
    if await target.get_attribute("role") == "gridcell":
        await target.click(timeout=8000)
        await target.press("Enter", timeout=8000)
        field = target.get_by_role("textbox")
    else:
        details = await _details(page, title, target)
        field = named(details, "Task title", "textbox")
        if not await field.first.is_visible():
            rename = await unique_control(
                named(details, "Rename task", "button"), "the Rename task control"
            )
            await rename.click(timeout=8000)
    editor = await unique_control(field, "an editable task title")
    await editor.fill(new_title, timeout=8000)
    require_area(page, "tasks")
    await editor.press("Enter", timeout=8000)
    updated = title == new_title or await wait_visible(replacement.nth(prior))
    return OutlookItemResult(
        name=new_title, outcome="updated" if updated else "unconfirmed"
    )


def _task_row(target: Locator) -> Locator:
    return target.locator(
        'xpath=ancestor-or-self::*[@role="row" or @role="listitem" or @role="option" or @data-testid="task-item"][1]'
    )


def _completion(scope: Locator, title: str) -> Locator:
    return named(
        scope,
        re.compile(
            rf"^(?:Mark as (?:completed|incomplete)|Complete task)(?: {re.escape(title)})?$",
            re.I,
        ),
        "checkbox",
        "radio",
        "button",
    )


async def _checked(control: Locator) -> bool:
    state = await control.evaluate(
        """control => {
            const checked = control.getAttribute('aria-checked') ?? control.getAttribute('aria-pressed');
            if (checked === 'true' || checked === 'false') return checked === 'true';
            return typeof control.checked === 'boolean' ? control.checked : null;
        }"""
    )
    if state is None:
        raise OutlookError("Outlook did not expose the task's completion state.")
    return bool(state)


async def set_task_completion(
    page: Page, title: str, completed: bool, list_name: str | None
) -> OutlookItemResult:
    await _open_list(page, list_name)
    target = await _task_target(page, title)
    control = _completion(_task_row(target), title)
    if not await control.count():
        control = _completion(await _details(page, title, target), title)
    checkbox = await unique_control(control, "the selected task's completion control")
    outcome: Literal["completed", "reopened", "unconfirmed"] = (
        "completed" if completed else "reopened"
    )
    if await _checked(checkbox) != completed:
        require_area(page, "tasks")
        await checkbox.click(timeout=8000)
        checked = "true" if completed else "false"
        native_state = ":checked" if completed else ":not(:checked)"
        changed = control.and_(
            page.locator(
                f'[aria-checked="{checked}"], [aria-pressed="{checked}"], input[type="checkbox"]{native_state}'
            )
        )
        if completed and not await wait_visible(changed, timeout=1500):
            await open_area(page, "tasks")
            await _expand_completed(page)
        if not await wait_visible(changed, timeout=5000):
            outcome = "unconfirmed"
        require_area(page, "tasks")
    return OutlookItemResult(name=title, outcome=outcome)


async def delete_task(
    page: Page, title: str, list_name: str | None
) -> OutlookItemResult:
    from playwright.async_api import TimeoutError as BrowserTimeout

    await _open_list(page, list_name)
    target = await _task_target(page, title)
    grid_task = await target.get_attribute("role") == "gridcell"
    details = await _details(page, title, target)
    delete = await unique_control(
        named(details, re.compile(r"^Delete task$", re.I), "button"),
        "the Delete task control",
    )
    require_area(page, "tasks")
    await delete.click(timeout=8000)
    confirm_name = re.compile(r"^Delete(?: task)?$", re.I)
    dialogs = page.locator('[role="dialog"]')
    if not grid_task:
        dialogs = dialogs.or_(page.locator('[role="alertdialog"]'))
    confirmation = (
        dialogs.locator("button")
        .filter(has_text=confirm_name)
        .or_(named(dialogs, confirm_name, "button"))
    )
    # The dialog can have no layout box while its confirmation button is visible.
    if await wait_visible(confirmation, timeout=8000 if grid_task else 1500):
        confirm = await unique_control(confirmation, "the task deletion confirmation")
        if grid_task:
            prompt = confirm.locator('xpath=ancestor::*[@role="dialog"][1]')
            label = await prompt.evaluate(
                """dialog => {
                    const ids = dialog.getAttribute('aria-labelledby')?.split(/\\s+/) ?? [];
                    return ids.map(id => document.getElementById(id)?.innerText).join(' ')
                        || dialog.getAttribute('aria-label') || dialog.innerText;
                }"""
            )
            message = " ".join(label.split())
            selected_title = re.match(
                r'^[“"](.+)[”"] will be permanently deleted\.', message
            )
            if selected_title is None or selected_title[1] != " ".join(title.split()):
                raise OutlookError(
                    "Microsoft To Do did not confirm the selected task's title."
                )
        require_area(page, "tasks")
        await confirm.click(timeout=8000)
        await confirm.wait_for(state="hidden", timeout=5000)
    require_area(page, "tasks")
    if grid_task:
        # While the confirmation is open, the task grid is hidden from the
        # accessibility tree and a missing row does not prove deletion.
        await open_area(page, "tasks")
        row_title = page.locator('[role="gridcell"]').filter(
            has=page.get_by_text(title, exact=True)
        )
        try:
            await row_title.first.wait_for(state="hidden", timeout=5000)
        except BrowserTimeout:
            return OutlookItemResult(name=title, outcome="unconfirmed")
        return OutlookItemResult(name=title, outcome="deleted")

    deleted = await wait_visible(
        notice(page, re.compile(r"^(?:Task deleted|Your task was deleted)\b", re.I)),
        timeout=5000,
    )
    return OutlookItemResult(
        name=title,
        outcome="deleted"
        if deleted or not await _task(page, title).count()
        else "unconfirmed",
    )
