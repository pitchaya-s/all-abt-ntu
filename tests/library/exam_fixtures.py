"""Synthetic SharePoint exam paper responses used by library tests."""

from io import BytesIO
from unittest.mock import patch

import httpx
from pypdf import PdfWriter
from pypdf.constants import UserAccessPermissions
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

ROOT = "/sites/lib-repository/exam-question-papers/Shared Documents"
HOST = "entuedu.sharepoint.com"
COOKIES = {"FedAuth": "fixture-fedauth", "rtFa": "fixture-rtfa"}
_REAL_CLIENT = httpx.AsyncClient


def file_row(paper_id, name, folder):
    directory = f"{ROOT}/{folder}"
    return {
        "Id": paper_id,
        "FileLeafRef": name,
        "FileRef": f"{directory}/{name}",
        "FileDirRef": directory,
        "FSObjType": 0,
    }


def pdf_fixture(*, encrypted=False):
    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    )
                }
            )
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 100 Td (Fixture exam paper) Tj ET")
    page[NameObject("/Contents")] = stream
    writer.add_blank_page(200, 200)
    if encrypted:
        writer.encrypt(
            user_password="",
            owner_password="fixture-owner",
            permissions_flag=UserAccessPermissions.PRINT,
        )
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def mocked_http(handler):
    return patch(
        "all_abt_ntu.shared.microsoft.sharepoint.AsyncClient",
        lambda **kwargs: _REAL_CLIENT(transport=httpx.MockTransport(handler), **kwargs),
    )
