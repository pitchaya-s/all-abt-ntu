"""Outlook session status and the inbox rows visible in the browser."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints, model_validator


InboxLimit = Annotated[int, Field(ge=1, le=25)]
MessageOffset = Annotated[int, Field(ge=0)]
ThreadLimit = Annotated[int, Field(ge=1, le=30)]
BodyLimit = Annotated[int, Field(ge=1, le=30_000)]
ItemID = Annotated[
    str, Field(min_length=4, max_length=128, pattern=r"^[A-Za-z0-9_+=/-]+$")
]
_TIME_ZONE = (
    "Outlook's name for the mailbox's time zone, such as Singapore Standard Time. "
    "received_at is stated in it. It is a Windows zone name, which stays the same "
    "when the clocks change for summer. Null when Outlook does not state it."
)
WorkspaceLimit = Annotated[int, Field(ge=1, le=300)]
PinnedFilter = Literal["include", "exclude", "only"]
# The choices in Outlook's own Filter menu above a message list.
ListFilter = Literal["all", "unread", "flagged", "to_me", "has_files", "mentions_me"]
InboxTab = Literal["focused", "other"]
ListCursor = Annotated[str, Field(min_length=1, max_length=600)]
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
    received_at: str | None = Field(
        default=None,
        description=(
            "received as an ISO 8601 date, with the time when Outlook states one, in the "
            "mailbox's own time zone. Null when Outlook does not state the full date."
        ),
    )
    preview: str | None = None
    unread: bool | None = None
    draft: bool | None = Field(
        default=None,
        description=(
            "Set when the row is a draft. Outlook opens a draft for editing, so it "
            "cannot be read as a message."
        ),
    )
    pinned: bool | None = None
    flagged: bool | None = None
    has_attachments: bool | None = Field(
        default=None,
        description=(
            "Whether Outlook marks the row as having attachments. A message that only "
            "links to a file in SharePoint or OneDrive is not marked."
        ),
    )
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
    filter: ListFilter = "all"
    total_in_view: int | None = Field(
        default=None,
        description=(
            "Rows Outlook counts in the whole list, before any pinned filter. "
            "Null when Outlook does not state it, as for search results that continue."
        ),
    )
    complete: bool = Field(
        default=False,
        description="Whether the list ends with the last row in messages. False means it continues.",
    )
    next_cursor: str | None = Field(
        default=None,
        description="Pass as cursor, with the other arguments unchanged, to get the rows that follow.",
    )
    inbox_unread_count: int | None = Field(
        default=None,
        description=(
            "Unread messages in the Inbox, from its badge. A row can be a conversation "
            "that holds several of them."
        ),
    )
    time_zone: str | None = Field(default=None, description=_TIME_ZONE)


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


class OutlookAttachment(BaseModel):
    name: str
    size: str | None = Field(default=None, description="As Outlook states it.")


class OutlookLink(BaseModel):
    text: str | None = None
    url: str


class OutlookMessageBody(BaseModel):
    item_id: str | None = Field(
        default=None,
        description=(
            "Outlook's own mark for this one message of the conversation. It stays the "
            "same when the conversation is read again or moved. Null when Outlook shows none."
        ),
    )
    sender: str | None = None
    to: list[str] = Field(
        default_factory=list, description="The names on the To line, as displayed."
    )
    cc: list[str] = Field(
        default_factory=list, description="The names on the Cc line, as displayed."
    )
    received: str | None = None
    received_at: str | None = Field(
        default=None,
        description="received as an ISO 8601 date and time in the mailbox's own time zone.",
    )
    subject: str | None = None
    body: str | None = None
    body_length: int | None = None
    next_body_offset: int | None = None
    automatic_reply: bool = False
    attachments: list[OutlookAttachment] = Field(default_factory=list)
    links: list[OutlookLink] = Field(
        default_factory=list,
        description="Where the body's links lead. Returned with the first part of a body.",
    )


class OutlookConversation(BaseModel):
    message_id: str
    subject: str | None = None
    message_count: int | None = Field(
        default=None,
        description="Messages Outlook counts in the conversation, automatic replies included.",
    )
    messages: list[OutlookMessageBody]
    undisplayed_messages: int = Field(
        default=0,
        description=(
            "Messages Outlook counts in the conversation but did not display, so they "
            "are missing here. Read the conversation again when this is above 0."
        ),
    )
    attachments: list[str] = Field(default_factory=list)
    message_offset: int = 0
    next_message_offset: int | None = None
    unread: bool | None = Field(
        default=None,
        description="Whether the conversation is unread after this call. Null when Outlook did not show it.",
    )
    time_zone: str | None = Field(default=None, description=_TIME_ZONE)


class OutlookBatchRead(BaseModel):
    message_id: str
    conversation: OutlookConversation | None = None
    error: str | None = Field(
        default=None,
        description="Why this conversation could not be read. The others are not affected.",
    )


class OutlookConversations(BaseModel):
    results: list[OutlookBatchRead] = Field(
        description="One entry for each message_id, in the order given."
    )


class OutlookSendResult(BaseModel):
    outcome: Literal["sent", "unconfirmed"]
    recipients: list[str]
    subject: str


class OutlookMessageUpdate(BaseModel):
    message_id: str
    outcome: Literal["read", "unread", "pinned", "unpinned", "moved", "unconfirmed"]
    folder: str | None = None
    unread: bool | None = Field(
        default=None,
        description="After a move: whether the message is unread where it went. Null when Outlook had not listed it there yet, and for an action that is not a move.",
    )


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
