"""Outlook session status and the inbox rows visible in the browser."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints, model_validator


InboxLimit = Annotated[int, Field(ge=1, le=25)]
MessageOffset = Annotated[int, Field(ge=0)]
ThreadLimit = Annotated[int, Field(ge=1, le=30)]
BodyLimit = Annotated[int, Field(ge=1, le=30_000)]
WorkspaceLimit = Annotated[int, Field(ge=1, le=300)]
PinnedFilter = Literal["include", "exclude", "only"]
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
OutlookName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)
]


class InboxMessage(BaseModel):
    message_id: str | None = None
    sender: str | None = None
    sender_email: str | None = None
    recipients: str | None = Field(
        default=None,
        description="Who the message is addressed to, for sent mail and drafts.",
    )
    subject: str | None = None
    received: str | None = Field(
        default=None,
        description="When the message was received or sent, as Outlook states it.",
    )
    preview: str | None = None
    unread: bool | None = None
    pinned: bool | None = None
    flagged: bool | None = None
    has_attachments: bool | None = None
    conversation_collapsed: bool | None = Field(
        default=None,
        description="Set when the row is a conversation, which can hold several messages.",
    )
    display_lines: list[str] = Field(default_factory=list)
    accessible_label: str | None = None


class InboxSnapshot(BaseModel):
    view: Literal["focused", "other", "inbox", "folder", "search"]
    folder: str | None = Field(
        default=None, description="The folder the rows were read from."
    )
    messages: list[InboxMessage]
    total_in_view: int | None = Field(
        default=None,
        description="Rows Outlook counts in the whole list, before any pinned filter.",
    )
    complete: bool = Field(
        default=False,
        description="Whether messages holds every row that matches. False means the list continues past the limit.",
    )
    inbox_unread_count: int | None = None


class OutlookFolder(BaseModel):
    name: str
    path: str = Field(
        description="The name with its parent folders, which tells apart folders that share a name."
    )
    selected: bool
    item_count: int | None = Field(
        default=None,
        description="Messages in the folder. A listing row can be a conversation of several.",
    )
    unread_count: int | None = None


class OutlookFolders(BaseModel):
    folders: list[OutlookFolder]


class OutlookMessageBody(BaseModel):
    sender: str | None = None
    received: str | None = None
    subject: str | None = None
    body: str | None = None
    body_length: int | None = None
    next_body_offset: int | None = None
    automatic_reply: bool = False


class OutlookConversation(BaseModel):
    message_id: str
    subject: str | None = None
    message_count: int | None = Field(
        default=None,
        description="Messages Outlook counts in the conversation, automatic replies included.",
    )
    messages: list[OutlookMessageBody]
    attachments: list[str] = Field(default_factory=list)
    message_offset: int = 0
    next_message_offset: int | None = None


class OutlookSendResult(BaseModel):
    outcome: Literal["sent", "unconfirmed"]
    recipients: list[str]
    subject: str


class OutlookMessageUpdate(BaseModel):
    message_id: str
    outcome: Literal["read", "unread", "pinned", "unpinned", "moved", "unconfirmed"]
    folder: str | None = None


class OutlookReplyResult(BaseModel):
    message_id: str
    outcome: Literal["sent", "unconfirmed"]


class OutlookForwardResult(OutlookReplyResult):
    recipients: list[str]


class OutlookDraftResult(BaseModel):
    outcome: Literal["saved", "unconfirmed"]
    recipients: list[str]
    subject: str


class OutlookAttachmentDownload(BaseModel):
    message_id: str
    attachment_name: str
    file_saved: str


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
    outcome: Literal["created", "updated", "deleted", "unconfirmed"]
    event: OutlookEventPreview


class OutlookEventTarget(BaseModel):
    label: OutlookName = Field(
        description="Exact accessible event name from the calendar workspace."
    )
    title: OutlookName = Field(
        description="Current event title, verified before an edit or deletion."
    )


class OutlookContact(BaseModel):
    first_name: OutlookName
    last_name: str = Field(default="", max_length=320)
    email: MailAddress | None = None


class OutlookItemResult(BaseModel):
    outcome: Literal[
        "created", "updated", "deleted", "completed", "reopened", "unconfirmed"
    ]
    name: str


class OutlookContactList(BaseModel):
    contacts: list[str]


class OutlookControl(BaseModel):
    role: str
    name: str
    occurrence: int = 1


class OutlookWorkspace(BaseModel):
    area: OutlookArea
    text: str
    controls: list[OutlookControl]
    controls_offset: int = 0
    next_controls_offset: int | None = None
    file_saved: str | None = None


class OutlookAction(BaseModel):
    kind: Literal[
        "click",
        "double_click",
        "right_click",
        "hover",
        "fill",
        "press",
        "select",
        "check",
        "uncheck",
        "upload",
        "download",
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
        "gridcell",
        "columnheader",
        "listitem",
        "checkbox",
        "radio",
        "switch",
        "textbox",
        "searchbox",
        "combobox",
        "spinbutton",
    ]
    name: str = Field(min_length=1, max_length=320)
    occurrence: int | None = Field(default=None, ge=1)
    value: str = Field(default="", max_length=30_000)
