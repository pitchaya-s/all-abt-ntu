"""Argument types shared by the InPlace tools."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import Field

_GUID = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
GUID = re.compile(_GUID)
FILE_ID = re.compile(
    rf"(?:template:\d{{1,9}}|document:[A-Za-z0-9-]{{1,64}}|attachment:{_GUID}:{_GUID})"
)

DateText = Annotated[
    str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD.")
]
OpportunityId = Annotated[
    str,
    Field(
        pattern=f"^{_GUID}$",
        description="An opportunity_id from inplace_list_opportunities.",
    ),
]
TypeId = Annotated[
    str,
    Field(pattern=f"^{_GUID}$", description="A type_id from inplace_list_filters."),
]
TagId = Annotated[
    str,
    Field(pattern=f"^{_GUID}$", description="A tag_id from inplace_list_filters."),
]
FileId = Annotated[
    str,
    Field(
        max_length=100,
        pattern=f"^{FILE_ID.pattern}$",
        description="A file_id from inplace_list_documents or inplace_get_opportunity.",
    ),
]
