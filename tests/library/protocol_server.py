from unittest.mock import AsyncMock, patch

import httpx

from all_abt_ntu.application import Application
from all_abt_ntu.shared.microsoft.profile import MicrosoftProfile
from tests.library.exam_fixtures import COOKIES, file_row, mocked_http, pdf_fixture
from tests.library.fixtures import fake_get
from tests.library.facility_fixtures import fake_facility_get, fake_schedule
from all_abt_ntu.server import main
from tests.shared.credential_fixtures import stored_credentials


if __name__ == "__main__":
    application = Application()
    row = file_row(
        21, "AC1104 2025-2026 Semester 2.pdf", "Undergraduates/2025-2026 Semester 2"
    )
    body = pdf_fixture()

    def exams(request):
        if request.url.path.endswith("/items"):
            return httpx.Response(200, json={"value": [row]})
        if request.url.path.endswith("/items(21)"):
            return httpx.Response(200, json=row)
        if request.url.path.endswith("/$value"):
            return httpx.Response(200, content=body)
        return httpx.Response(404)

    with (
        stored_credentials(),
        patch.object(MicrosoftProfile, "remembered", return_value=True),
        patch.object(application.library.http, "get", side_effect=fake_get),
        patch.object(
            application.library_facilities.http, "get", side_effect=fake_facility_get
        ),
        patch.object(
            application.library_session,
            "_get_schedule",
            side_effect=lambda path, date, refresh: fake_schedule(date, space_id=100),
        ),
        patch.object(
            application.outlook_session, "site_cookies", AsyncMock(return_value=COOKIES)
        ),
        mocked_http(exams),
    ):
        main("personal", application=application)
