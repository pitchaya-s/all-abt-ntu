"""Turn InPlace's JSON into the InPlace models.

InPlace gives times in Singapore time without a zone, and leaves a missing date as
the year 1. Fields it may leave out are read with care: many shapes here come from
the portal's own code, not from a filled-in account.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from all_abt_ntu.shared.sitefinity import lines

from .models import (
    CalendarEvent,
    Contact,
    Count,
    EventKind,
    FileRef,
    Notification,
    Opportunity,
    OpportunityCounts,
    OpportunitySummary,
    OpportunityType,
    Placement,
    RequirementGroup,
    RequirementRule,
    Requirements,
    SharedDocument,
    Tag,
    ToDo,
)
from .transport import PORTAL

SINGAPORE = timezone(timedelta(hours=8))
# Application states as InPlace numbers them.
APPLICATION_STATUSES = (
    "Viewed",
    "Registered",
    "Applied",
    "Unsuccessful",
    "Pending",
    "Interview",
    "Successful",
    "StudentDeclined",
    "Placed",
    "PreAllocated",
    "Offered",
    "ShortListed",
    "Attended",
    "PendingAcademicApproval",
)
_EVENT_KINDS: dict[int, EventKind] = {0: "placement", 1: "engagement", 2: "appointment"}
_SPACE = re.compile(r"\s+")
_BLANKS = re.compile(r"\n{3,}")
_TAG = re.compile(r"<[a-zA-Z/][^>]*>")


def text(value: Any) -> str | None:
    """One line of text, or None when the field is empty."""
    if not isinstance(value, str):
        return None
    if _TAG.search(value):
        value = " ".join(lines(value) or [])
    return _SPACE.sub(" ", value).strip() or None


def block(value: Any) -> str | None:
    """Paragraphs of text, from plain text or markup."""
    if not isinstance(value, str):
        return None
    if _TAG.search(value):
        return "\n".join(lines(value) or []) or None
    rows = [_SPACE.sub(" ", row).strip() for row in value.replace("\r", "").split("\n")]
    return _BLANKS.sub("\n\n", "\n".join(rows)).strip() or None


def moment(value: Any) -> str | None:
    """A Singapore time, ISO 8601 with its offset; None for a missing date."""
    if not isinstance(value, str) or len(value) < 19:
        return None
    try:
        parsed = datetime.fromisoformat(value[:19])
    except ValueError:
        return None
    if parsed.year <= 1:
        return None
    return parsed.isoformat() + "+08:00"


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def whole(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _list(value: Any) -> list[dict]:
    return (
        [item for item in value if isinstance(item, dict)]
        if isinstance(value, list)
        else []
    )


def durations(value: Any) -> list[str]:
    found = []
    for item in _list(value):
        amount = _number(item.get("duration"))
        unit = (text(item.get("durationType")) or "").lower().rstrip("s")
        if amount is not None and unit:
            found.append(f"{amount:g} {unit}{'' if amount == 1 else 's'}")
    return found


def _salary(item: dict) -> str | None:
    low, high = (
        _number(item.get("salaryAmountMin")),
        _number(item.get("salaryAmountMax")),
    )
    if low is None and high is None:
        return None
    amounts = "–".join(f"{amount:g}" for amount in (low, high) if amount is not None)
    if low is not None and low == high:
        amounts = f"{low:g}"
    currency = text(item.get("salaryCurrency"))
    period = text(item.get("salaryPeriod"))
    return " ".join(
        part for part in (currency, amounts, period and f"per {period}") if part
    )


def errors(data: Any) -> str | None:
    """InPlace's own explanation of a refused change, if it gave one."""
    found = data.get("errors") if isinstance(data, dict) else None
    messages = [
        message
        for item in (found if isinstance(found, list) else [])
        if (
            message := text(item)
            if isinstance(item, str)
            else text(item.get("message") or item.get("errorMessage"))
            if isinstance(item, dict)
            else None
        )
    ]
    return "; ".join(messages)[:300] or None


def opportunity_url(opportunity_id: str) -> str:
    return f"{PORTAL}/opportunity/{opportunity_id}"


# ---- overview and filters ---------------------------------------------------


def to_do(item: dict) -> ToDo | None:
    description = text(item.get("description"))
    if description is None:
        return None
    return ToDo(
        description=description,
        kind=text(item.get("toDoItemTypeDescription")),
        due=moment(item.get("prerequisiteDueDate")),
        closes=moment(item.get("closeDate")),
        submitted=moment(item.get("submittedOn")),
        actioned=item.get("hasBeenActioned") is True,
    )


def to_dos(*sources: Any) -> list[ToDo]:
    found: list[ToDo] = []
    for item in (item for source in sources for item in _list(source)):
        parsed = to_do(item)
        if parsed is not None and parsed not in found:
            found.append(parsed)
    return found


def notification(item: dict) -> Notification | None:
    title, body = text(item.get("title")), text(item.get("description"))
    if title is None and body is None:
        return None
    kind = item.get("notificationType")
    return Notification(
        title=title,
        text=body,
        kind=str(kind)
        if isinstance(kind, int) and not isinstance(kind, bool)
        else text(kind),
    )


def count(data: Any) -> Count:
    data = data if isinstance(data, dict) else {}
    return Count(
        total=whole(data.get("totalCount")) or 0, new=whole(data.get("newCount")) or 0
    )


def opportunity_counts(data: Any) -> OpportunityCounts:
    data = data if isinstance(data, dict) else {}
    types = []
    for item in _list(data.get("opportunityTypeCounts")):
        type_id = text(item.get("opportunityTypeId"))
        name = text(item.get("opportunityType"))
        if type_id and name:
            types.append(
                OpportunityType(
                    type_id=type_id,
                    name=name,
                    total=whole(item.get("totalCount")) or 0,
                    new=whole(item.get("newCount")) or 0,
                )
            )
    return OpportunityCounts(
        total=whole(data.get("totalCount")) or 0,
        new=whole(data.get("totalNewCount")) or 0,
        types=types,
    )


def tags(data: Any) -> list[Tag]:
    found = []
    for item in _list(data):
        tag_id = text(item.get("keyWordId") or item.get("keywordId"))
        name = text(item.get("description"))
        if tag_id and name:
            found.append(Tag(tag_id=tag_id, name=name))
    return sorted(found, key=lambda tag: tag.name.lower())


# ---- opportunities ------------------------------------------------------------


def opportunity_summary(item: dict) -> OpportunitySummary | None:
    opportunity_id = text(item.get("opportunityId"))
    name = text(item.get("opportunityName"))
    if not opportunity_id or not name:
        return None
    return OpportunitySummary(
        opportunity_id=opportunity_id,
        name=name,
        type=text(item.get("opportunityType")),
        agency=None
        if item.get("displayAgencyAnonymous")
        else text(item.get("agencyName")),
        new=item.get("isNew") is True,
        shortlisted=item.get("isShortlisted") is True,
        application_status=text(item.get("applicationStatus")),
        starts=moment(item.get("startDate")),
        ends=moment(item.get("endDate")),
        durations=durations(item.get("experienceDurations")),
        applications_open=moment(item.get("applicationStartDate")),
        applications_close=moment(item.get("applicationEndDate")),
        can_apply=item.get("candidateCanApply") is True,
        places=whole(item.get("places")),
        places_available=whole(item.get("availablePlaces")),
        applications=whole(item.get("applicationCount")),
        salary=_salary(item),
        url=opportunity_url(opportunity_id),
    )


def _status_name(value: Any) -> str | None:
    number = whole(value)
    if number is None or not 1 <= number <= len(APPLICATION_STATUSES):
        return None
    return APPLICATION_STATUSES[number - 1]


def _contacts(value: Any) -> list[Contact]:
    found = []
    for item in _list(value):
        contact = Contact(
            name=text(item.get("name")),
            title=text(item.get("title")),
            email=text(item.get("email")),
            phone=text(item.get("phone")),
        )
        if any(contact.model_dump().values()):
            found.append(contact)
    return found


def attachment_id(opportunity_id: str, document_id: str) -> str:
    return f"attachment:{opportunity_id}:{document_id}"


def attachments(opportunity_id: str, value: Any) -> list[FileRef]:
    found = []
    for item in _list(value):
        document_id, name = text(item.get("documentId")), text(item.get("documentName"))
        if document_id and name:
            found.append(
                FileRef(file_id=attachment_id(opportunity_id, document_id), name=name)
            )
    return found


def opportunity(data: Any, opportunity_id: str) -> Opportunity:
    data = data if isinstance(data, dict) else {}
    duration = _number(data.get("duration"))
    unit = text(data.get("durationType"))
    shown = durations(data.get("experienceDurations")) or durations(
        [{"duration": duration, "durationType": unit}]
    )
    return Opportunity(
        opportunity_id=opportunity_id,
        title=text(data.get("title")) or "",
        type=text(data.get("opportunityType")),
        agency=None
        if data.get("displayAgencyAnonymous")
        else text(data.get("agencyName")),
        description=block(data.get("description")) or "",
        tags=[
            name
            for item in _list(data.get("keywords"))
            if (name := text(item.get("description")))
        ],
        experiences=[
            name
            for item in _list(data.get("experiences"))
            if (
                name := text(
                    item.get("experienceDescription") or item.get("description")
                )
            )
        ],
        durations=shown,
        starts=moment(data.get("startDate")),
        ends=moment(data.get("endDate")),
        applications_open=moment(data.get("applicationStartDate")),
        applications_close=moment(data.get("applicationEndDate")),
        applications_not_yet_open=data.get("applicationsNotYetOpen") is True,
        application_limit_reached=data.get("maxApplicationsReached") is True
        or data.get("applicationsLimitReached") is True,
        can_apply=data.get("canApply") is True,
        can_withdraw=data.get("canWithdraw") is True,
        application_status=_status_name(data.get("applicationStatusId")),
        application_instructions=block(data.get("applicationInstructions")),
        application_requirements=block(data.get("applicationRequirements")),
        places_available=whole(data.get("placesAvailable"))
        if data.get("displayPlacesAvailable") is not False
        else None,
        team_applications_only=data.get("allowTeamApplicationsOnly") is True,
        salary=_salary(data) if data.get("salaryDisplayToCandidates") else None,
        contacts=_contacts(data.get("contacts")),
        coordinators=_contacts(data.get("coordinators")),
        attachments=attachments(opportunity_id, data.get("attachments")),
        url=opportunity_url(opportunity_id),
    )


# ---- requirements, placements and calendar -------------------------------------


def requirements(data: Any) -> Requirements:
    data = data if isinstance(data, dict) else {}
    groups = []
    for group in _list(data.get("experienceRequirements")):
        rules = [
            RequirementRule(
                duration=text(rule.get("requiredDuration")) or "",
                experiences=[
                    name
                    for value in rule.get("requiredExperiences") or []
                    if (name := text(value))
                ],
                minimum=_number(rule.get("durationMin")),
                maximum=_number(rule.get("durationMax")),
                unit=(text(rule.get("durationType")) or "").lower() or None,
                cumulative=rule.get("isCumulative") is True,
            )
            for rule in _list(group.get("requirements"))
        ]
        placements = group.get("placements")
        groups.append(
            RequirementGroup(
                name=text(group.get("requirementGroupName")) or "",
                rules=rules,
                placements=len(placements) if isinstance(placements, list) else 0,
                percent_logged=_number(group.get("percentageHoursLogged")),
                percent_allocated=_number(group.get("percentageAllocated")),
            )
        )
    return Requirements(
        unit=(text(data.get("unitOfMeasureType")) or "").lower() or None,
        required=_number(data.get("totalHoursRequired")),
        completed=_number(data.get("totalHoursCompleted")),
        allocated=_number(data.get("totalHoursAllocated")),
        remaining=_number(data.get("totalHoursRemaining")),
        groups=groups,
    )


def _names(value: Any) -> list[str]:
    if isinstance(value, str):
        return [name] if (name := text(value)) else []
    found = []
    for item in _list(value):
        name = text(item.get("name") or item.get("fullName") or item.get("displayName"))
        if name:
            found.append(name)
    return found


def placement(item: dict) -> Placement:
    return Placement(
        title=text(item.get("title") or item.get("name")),
        status=text(item.get("status") or item.get("confirmedStatus")),
        starts=moment(item.get("startDate")),
        ends=moment(item.get("endDate")),
        durations=durations(item.get("experienceDurations")),
        new=item.get("isNew") is True,
        supervisors=_names(item.get("supervisors")),
    )


def placements(data: Any) -> list[Placement]:
    return [placement(item) for item in _list(data)]


def calendar_event(item: dict) -> CalendarEvent:
    tip = item.get("placementToolTipModel")
    tip = tip if isinstance(tip, dict) else {}
    kind = item.get("eventTypeEnum", item.get("eventType"))
    return CalendarEvent(
        title=text(item.get("title")),
        kind=_EVENT_KINDS.get(kind) if isinstance(kind, int) else None,
        starts=moment(item.get("start")),
        ends=moment(item.get("end")),
        all_day=item.get("isAllDay") is True,
        location=text(item.get("location")),
        host=text(item.get("hostTitle")),
        description=block(item.get("longDescription") or item.get("description")),
        meeting_link=text(item.get("meetingLink")),
        placement_group=text(tip.get("allocationGroupName")),
        placement_status=text(tip.get("placementStatus")),
    )


def calendar_events(data: Any) -> list[CalendarEvent]:
    data = data if isinstance(data, dict) else {}
    events = [calendar_event(item) for item in _list(data.get("events"))]
    return sorted(events, key=lambda event: event.starts or "")


# ---- shared documents ---------------------------------------------------------


def shared_document_id(item: dict) -> str | None:
    """A file id for a shared document: an uploaded one, or one InPlace fills in."""
    document, template = item.get("documentId"), item.get("documentTemplateId")
    if (
        isinstance(document, (int, str))
        and not isinstance(document, bool)
        and str(document)
    ):
        return f"document:{document}"
    if isinstance(template, int) and not isinstance(template, bool):
        return f"template:{template}"
    return None


def shared_document(item: dict, archived: bool) -> SharedDocument | None:
    file_id, title = shared_document_id(item), text(item.get("title"))
    if file_id is None or title is None:
        return None
    return SharedDocument(
        file_id=file_id,
        title=title,
        file_name=text(item.get("fileName")),
        source=text(item.get("source")),
        uploaded=moment(item.get("uploadDate")),
        last_viewed=moment(item.get("lastViewed")),
        archived=archived,
    )
