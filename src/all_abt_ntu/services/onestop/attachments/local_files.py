"""Safe selection and reading of local upload files."""

import mimetypes
from pathlib import Path

from all_abt_ntu.shared import local_files
from ..models import OneStopError

MAX_BYTES = 20_000_000


def upload_directory() -> Path:
    return local_files.upload_directory(
        "NTU_ONESTOP_UPLOAD_DIR", "onestop-uploads", OneStopError
    )


def upload_file(path, maximum=MAX_BYTES):
    name, data = local_files.read_upload(
        path, upload_directory(), maximum, OneStopError
    )
    return name, mimetypes.guess_type(name)[0] or "application/octet-stream", data
