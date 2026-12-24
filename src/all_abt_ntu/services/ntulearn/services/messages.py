"""Read Blackboard mailbox conversations without marking messages as read."""

from typing import Literal
from datetime import datetime
from ..contracts import CourseReference, LearnID, Offset, PageSize, RequestBudget


import asyncio
import hashlib
import json

from ..client.client import PREFIX, identifier, mapping, model, page_parameters
from ..models import LearnError, MessageDetail, Messages, MessageSummary, Person
from ..parser.response import record_page, required, text
from .people import person
from .scan import CLOSED, LimitReached, Scan, aware, pages, resolve_course_ids


def _cursor(query):
    params = {
        name: values[0] if len(values) == 1 else tuple(values)
        for name, values in query.items()
    }
    for name in params.keys() & {"limit", "offset"}:
        value = params[name]
        try:
            if not isinstance(value, str) or not value.isdecimal():
                raise ValueError
            params[name] = int(value)
        except ValueError:
            raise LearnError("NTULearn returned an invalid mailbox cursor.") from None
    return params


async def _rows(client, scan, path, refresh):
    params = {"limit": 100, "offset": 0}
    requested = set()
    seen_rows = set()
    tried_offset = False
    while True:
        requested.add(tuple(sorted(params.items())))
        data = await scan.get(client, path, params, refresh)
        rows, next_query = record_page(data, path)
        new_rows = []
        for row in rows:
            identity = hashlib.sha256(
                json.dumps(
                    row, sort_keys=True, separators=(",", ":"), default=str
                ).encode()
            ).digest()
            if identity not in seen_rows:
                seen_rows.add(identity)
                new_rows.append(row)
        for row in new_rows:
            yield row
        if next_query is None:
            return
        next_params = _cursor(next_query)
        if not rows and next_params == params:
            # Blackboard's summary can repeat the final offset on an empty page.
            return
        if tuple(sorted(next_params.items())) in requested or (rows and not new_rows):
            scan.issue(
                "messages",
                "NTULearn returned a non-advancing mailbox cursor; unique messages were retained.",
            )
            offset = params.get("offset")
            if (
                tried_offset
                or not new_rows
                or not isinstance(offset, int)
                or next_params != params
            ):
                return
            tried_offset = True
            next_params["offset"] = offset + len(rows)
        params = next_params


def _summary(row, conversation, course_id, own_id):
    sender = person(mapping(row, "sender"), required(row, "senderId"))
    return model(
        MessageSummary,
        id=required(row, "id"),
        course_id=course_id,
        conversation_id=required(conversation, "id"),
        sender=sender,
        subject=row.get("subject") or conversation.get("subject"),
        created=row.get("postDate"),
        read=row.get("isRead"),
        folder="sent" if sender.id == own_id else "inbox",
    )


def _messages(conversation):
    rows = conversation.get("messages")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise LearnError("NTULearn returned an unfamiliar conversation format.")
    total = conversation.get("totalCount")
    if total is not None and (type(total) is not int or total < 0):
        raise LearnError("NTULearn returned an unfamiliar conversation message count.")
    return rows


async def _mailbox(client, scan, course_id, refresh):
    courses = (
        await resolve_course_ids(client, scan, [course_id], refresh)
        if course_id is not None
        else None
    )
    own = await scan.get(client, PREFIX + "/users/me", refresh=refresh)
    own_id = identifier(required(own, "id"))
    if courses is None:
        closed = {
            course.id
            async for course in pages(
                scan, client.list_courses, "courses", refresh=refresh
            )
            if course.available in CLOSED
        }
        courses = [
            identifier(required(row, "courseId"))
            async for row in _rows(
                client, scan, "/learn/api/v1/messages/summary", refresh
            )
            if row.get("isCourseMessagesEnabled") is not False
            and row.get("isUserAvailable") is not False
        ]
        unread = closed.intersection(courses)
        if unread:
            scan.issue(
                "messages",
                f"Courses now closed to you, whose messages cannot be read: {len(unread)}.",
            )
            courses = [course for course in courses if course not in unread]

    async def course_conversations(course):
        summaries = []
        try:
            async for conversation in _rows(
                client, scan, f"/learn/api/v1/courses/{course}/conversations", refresh
            ):
                rows = _messages(conversation)
                if conversation.get("totalCount", len(rows)) > len(rows):
                    conversation = await scan.get(
                        client,
                        f"/learn/api/v1/courses/{course}/conversations/{identifier(required(conversation, 'id'))}",
                        refresh=refresh,
                    )
                    rows = _messages(conversation)
                    if conversation.get("totalCount", len(rows)) > len(rows):
                        scan.issue(
                            "messages",
                            "Only part of this conversation was published; available messages are retained.",
                            course,
                        )
                for row in rows:
                    summaries.append(
                        (_summary(row, conversation, course, own_id), row, conversation)
                    )
        except LimitReached as error:
            if not any(issue.message == str(error) for issue in scan.issues):
                scan.issue("messages", error)
        except LearnError as error:
            scan.issue("messages", error, course)
        return summaries

    semaphore = asyncio.Semaphore(4)

    async def bounded_course(course):
        async with semaphore:
            return await course_conversations(course)

    results = await asyncio.gather(
        *(bounded_course(course) for course in dict.fromkeys(courses))
    )
    for conversations in results:
        for item in conversations:
            yield item


async def list_messages(
    client,
    folder: Literal["inbox", "sent"] = "inbox",
    course_id: CourseReference | None = None,
    since: datetime | None = None,
    unread_only: bool = False,
    limit: PageSize = 50,
    offset: Offset = 0,
    max_requests: RequestBudget = 100,
    refresh: bool = False,
) -> Messages:
    "List Blackboard inbox/sent messages through readable course conversations, without marking them read. Scope course_id to reduce requests. Use returned IDs for ntulearn_read_message. Inspect complete/issues before treating results as a full mailbox."
    async with client.session.operation():
        page_parameters(limit, offset)
        if folder not in {"inbox", "sent"}:
            raise LearnError("folder must be inbox or sent.")
        aware(since, "since")
        scan = Scan(max_requests)
        messages = []
        try:
            async for summary, _, _ in _mailbox(client, scan, course_id, refresh):
                if summary.folder != folder or (
                    unread_only and summary.read is not False
                ):
                    continue
                if since is not None and (
                    summary.created is None or summary.created < since
                ):
                    if summary.created is None:
                        scan.issue(
                            "messages",
                            "A message has no published timestamp and could not be filtered by since.",
                            summary.course_id,
                        )
                    continue
                messages.append(summary)
        except LearnError as error:
            scan.issue("messages", error)
        messages.sort(
            key=lambda row: row.created.timestamp() if row.created else float("-inf"),
            reverse=True,
        )
        return model(
            Messages,
            folder=folder,
            messages=messages[offset : offset + limit],
            offset=offset,
            next_offset=offset + limit if offset + limit < len(messages) else None,
            **scan.metadata(),
        )


async def read_message(
    client,
    message_id: LearnID,
    course_id: CourseReference | None = None,
    conversation_id: LearnID | None = None,
    max_requests: RequestBudget = 100,
    refresh: bool = False,
) -> MessageDetail:
    "Read a message's full body and published conversation recipients. Supply course_id and conversation_id from ntulearn_list_messages for direct lookup, or omit both for a bounded mailbox search. Conversation participants may differ from a message's exact To/Cc/Bcc recipients; this scope is explicit in the result. When includes_all_course_members is true, recipients lists only people with a published name and recipient_count gives the total. Does not mark messages read."
    async with client.session.operation():
        message_id = identifier(message_id)
        if (course_id is None) != (conversation_id is None):
            raise LearnError(
                "Supply course_id and conversation_id together, or omit both to search the mailbox."
            )
        scan = Scan(max_requests)
        if course_id is not None:
            conversation_id = identifier(conversation_id)
            course_id = (await resolve_course_ids(client, scan, [course_id], refresh))[
                0
            ]
            own, conversation = await asyncio.gather(
                scan.get(client, PREFIX + "/users/me", refresh=refresh),
                scan.get(
                    client,
                    f"/learn/api/v1/courses/{course_id}/conversations/{conversation_id}",
                    refresh=refresh,
                ),
            )
            candidates = [
                (
                    _summary(row, conversation, course_id, required(own, "id")),
                    row,
                    conversation,
                )
                for row in _messages(conversation)
            ]
        else:
            candidates = []
            async for item in _mailbox(client, scan, None, refresh):
                candidates.append(item)
        for summary, row, conversation in candidates:
            if summary.id != message_id:
                continue
            if course_id is None:
                conversation = await scan.get(
                    client,
                    f"/learn/api/v1/courses/{summary.course_id}/conversations/{summary.conversation_id}",
                    refresh=refresh,
                )
                row = next(
                    (
                        item
                        for item in _messages(conversation)
                        if item.get("id") == message_id
                    ),
                    None,
                )
                if row is None:
                    raise LearnError(
                        "The selected message is no longer present in its conversation."
                    )
            body = row.get("body")
            if isinstance(body, dict):
                if not any(key in body for key in ("rawText", "displayText")):
                    raise LearnError(
                        "NTULearn returned an unfamiliar message body format."
                    )
                body = body["rawText"] if "rawText" in body else body["displayText"]
            known = conversation.get("participantsNotInACategory", [])
            ids = conversation.get("participantIds", [])
            excluded = conversation.get("excludedParticipantIds", [])
            categories = conversation.get("recipientCategory", [])
            if not all(
                isinstance(value, list) for value in (known, ids, excluded, categories)
            ) or any(not isinstance(user, dict) for user in known):
                raise LearnError(
                    "NTULearn returned unfamiliar conversation recipients."
                )
            people = {required(user, "id"): person(user) for user in known}
            for user_id in ids:
                people.setdefault(identifier(user_id), Person(id=user_id))
            recipients = [
                user
                for user in people.values()
                if user.id != summary.sender.id and user.id not in excluded
            ]
            recipient_count = len(recipients)
            everyone = conversation.get("includesAllMembers")
            if everyone is True:
                # A whole course can be thousands of people, most without a name here.
                recipients = [user for user in recipients if user.name]
            return model(
                MessageDetail,
                message=summary,
                body=text(body),
                recipients=recipients,
                recipient_count=recipient_count,
                recipient_categories=categories,
                excluded_participant_ids=excluded,
                includes_all_course_members=everyone,
                **scan.metadata(),
            )
        raise LearnError(
            "Message not found within the readable mailbox and request budget; use course_id and conversation_id from ntulearn_list_messages."
        )
