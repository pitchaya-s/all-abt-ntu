"""Synthetic public map data for stdio interoperability checks."""

from unittest.mock import patch

from contextlib import nullcontext

from all_abt_ntu.application import Application
from tests.mazemap.fixtures import fake_get
from all_abt_ntu.server import main


if __name__ == "__main__":
    application = Application()
    with patch.object(
        application.mazemap,
        "_get",
        side_effect=lambda *args, **kwargs: nullcontext(fake_get(*args, **kwargs)),
    ):
        main(application=application)
