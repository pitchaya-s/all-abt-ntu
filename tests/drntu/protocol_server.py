"""Offline DR-NTU fixtures for shared MCP interoperability checks."""

from unittest.mock import patch

from all_abt_ntu.application import Application
from tests.drntu.fixtures import fake_get
from tests.drntu.oai_fixtures import fake_get as oai_get
from all_abt_ntu.server import main


if __name__ == "__main__":
    application = Application()
    with (
        patch.object(application.research, "get", side_effect=fake_get),
        patch.object(application.research_oai, "get", side_effect=oai_get),
    ):
        main(application=application)
