"""Manage tasks through the signed-in Microsoft To Do workspace."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

from .controls import named, notice, unique_control, visible, wait_visible
from ..models import OutlookItemResult, OutlookWorkspace
from .session import OutlookError
from .workspace import open_area, require_area, snapshot

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page


async def _open_list(page: Page, list_name: str | None) -> None:
    await open_area(page, "tasks")
    if list_name is not None:
        lists = page.get_by_label("Lists", exact=True).or_(
            page.get_by_role("navigation", name="Lists", exact=True)
        )
        target = await unique_control(
            named(lists, list_name, "link", "button", "treeitem", "option"),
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
    require_area(page, "tasks")


def _task(page: Page, title: str) -> Locator:
    task_items = page.locator(
        ':is([role="listitem"], [role="option"], [data-testid="task-item"]) button,'
        ' :is([role="listitem"], [role="option"], [data-testid="task-item"]) [role="button"],'
        ' [aria-label^="Task " i], [aria-label^="Completed task " i], [aria-label^="Task," i]'
    )
    return named(
        page,
        re.compile(rf"^(?:(?:Completed )?Task[,\s:]+)?{re.escape(title)}$", re.I),
        "button",
    ).and_(task_items)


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
        named(page, re.compile(r"^Add a task(?: to .+)?$", re.I), "textbox"),
        "the Add a task field",
    )
    await entry.fill(title, timeout=8000)
    require_area(page, "tasks")
    await entry.press("Enter", timeout=8000)
    created = await wait_visible(task.nth(existing))
    return OutlookItemResult(
        name=title, outcome="created" if created else "unconfirmed"
    )


async def _details(page: Page, title: str) -> Locator:
    target = await unique_control(_task(page, title), "the requested task")
    require_area(page, "tasks")
    await target.click(timeout=8000)
    label = re.compile(rf"^Details for task[,\s:]+{re.escape(title)}$", re.I)
    return await unique_control(
        named(page, label, "region", "dialog", "complementary").or_(
            page.get_by_label(label)
        ),
        "the selected task's details",
    )


async def rename_task(
    page: Page, title: str, new_title: str, list_name: str | None
) -> OutlookItemResult:
    await _open_list(page, list_name)
    details = await _details(page, title)
    replacement = _task(page, new_title)
    prior = await replacement.count()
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


def _completion(scope: Locator) -> Locator:
    return named(
        scope,
        re.compile(r"^(?:Mark as (?:completed|incomplete)|Complete task)$", re.I),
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
    from playwright.async_api import TimeoutError as BrowserTimeout

    await _open_list(page, list_name)
    target = await unique_control(_task(page, title), "the requested task")
    row = target.locator(
        'xpath=ancestor-or-self::*[@role="listitem" or @role="option" or @data-testid="task-item"][1]'
    )
    control = _completion(row)
    if not await control.count():
        control = _completion(await _details(page, title))
    checkbox = await unique_control(control, "the selected task's completion control")
    outcome: Literal["completed", "reopened", "unconfirmed"] = (
        "completed" if completed else "reopened"
    )
    if await _checked(checkbox) != completed:
        handle = await checkbox.element_handle(timeout=5000)
        require_area(page, "tasks")
        await checkbox.click(timeout=8000)
        try:
            await page.wait_for_function(
                """([element, completed]) => {
                    const state = element.getAttribute('aria-checked') ?? element.getAttribute('aria-pressed');
                    return element.isConnected &&
                        (state === null ? element.checked === completed : state === String(completed));
                }""",
                arg=[handle, completed],
                timeout=5000,
            )
        except BrowserTimeout:
            outcome = "unconfirmed"
    return OutlookItemResult(name=title, outcome=outcome)


async def delete_task(
    page: Page, title: str, list_name: str | None
) -> OutlookItemResult:
    await _open_list(page, list_name)
    details = await _details(page, title)
    delete = await unique_control(
        named(details, "Delete task", "button"), "the Delete task control"
    )
    require_area(page, "tasks")
    await delete.click(timeout=8000)
    prompt = visible(
        page.get_by_role("alertdialog").or_(
            page.get_by_role(
                "dialog", name=re.compile(r"^Delete (?:this )?task\??$", re.I)
            )
        )
    )
    if await wait_visible(prompt, timeout=1500):
        confirm = await unique_control(
            named(prompt, re.compile(r"^Delete(?: task)?$", re.I), "button"),
            "the task deletion confirmation",
        )
        require_area(page, "tasks")
        await confirm.click(timeout=8000)
    require_area(page, "tasks")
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
