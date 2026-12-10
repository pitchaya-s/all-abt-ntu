"""Argument types shared by the Student Intranet tools."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

Kind = Literal["page", "document", "event", "site"]
DateText = Annotated[
    str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD.")
]
SiteName = Annotated[
    str,
    Field(
        min_length=1,
        max_length=300,
        description="An office or school site: its address, or its path such as dept/sasd/oas from intranet_list_sites.",
    ),
]
