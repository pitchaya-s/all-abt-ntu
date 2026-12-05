"""Outlook session status and the inbox rows visible in the browser."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints, model_validator

from shared.microsoft.login import MicrosoftAuthStatus


InboxLimit = Annotated[int, Field(ge=1, le=25)]
MessageID = Annotated[
    str, Field(min_length=8, max_length=512, pattern=r"^[A-Za-z0-9_+=/-]+$")
]
OutlookArea = Literal["mail", "calendar", "people", "tasks", "settings"]
MailAddress = Annotated[
    str,
    Field(
        min_length=3, max_length=254, pattern=r"^[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+$"
    ),
]
MailRecipients = Annotated[list[MailAddress], Field(min_length=1, max_length=50)]


class OutlookAuthStatus(MicrosoftAuthStatus):
    approval_number: str | None = None


class InboxMessage(BaseModel):
    message_id: str | None = None
    sender: str | None = None
    subject: str | None = None
    received: str | None = None
    preview: str | None = None
    unread: bool | None = None
    display_lines: list[str] = Field(default_factory=list)
    accessible_label: str | None = None


class InboxSnapshot(BaseModel):
    view: Literal["focused", "other", "inbox"]
    messages: list[InboxMessage]
    total_in_view: int | None = None


class OutlookFolder(BaseModel):
    name: str
    selected: bool


class OutlookFolders(BaseModel):
    folders: list[OutlookFolder]


class OutlookMessageBody(BaseModel):
    sender: str | None = None
    received: str | None = None
    subject: str | None = None
    body: str | None = None


class OutlookConversation(BaseModel):
    message_id: str
    subject: str | None = None
    messages: list[OutlookMessageBody]


class OutlookSendResult(BaseModel):
    outcome: Literal["sent", "unconfirmed"]
    recipients: list[str]
    subject: str


class OutlookEvent(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    start: NaiveDatetime
    end: NaiveDatetime

    @model_validator(mode="after")
    def validate_times(self) -> "OutlookEvent":
        if self.start >= self.end:
            raise ValueError("End must be later than start.")
        if any(value.second or value.microsecond for value in (self.start, self.end)):
            raise ValueError("Enter calendar times to the minute.")
        return self


class OutlookEventPreview(BaseModel):
    event: OutlookEvent
    start_zone: str
    end_zone: str


class OutlookEventResult(BaseModel):
    outcome: Literal["created", "unconfirmed"]
    event: OutlookEventPreview


class OutlookControl(BaseModel):
    role: str
    name: str


class OutlookWorkspace(BaseModel):
    area: OutlookArea
    text: str
    controls: list[OutlookControl]
    file_saved: str | None = None


class OutlookAction(BaseModel):
    kind: Literal[
        "click", "fill", "press", "select", "check", "uncheck", "upload", "download"
    ]
    role: Literal[
        "button",
        "link",
        "tab",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "option",
        "treeitem",
        "row",
        "checkbox",
        "radio",
        "switch",
        "textbox",
        "searchbox",
        "combobox",
        "spinbutton",
    ]
    name: str = Field(min_length=1, max_length=320)
    occurrence: int | None = Field(default=None, ge=1, le=100)
    value: str = Field(default="", max_length=30_000)
