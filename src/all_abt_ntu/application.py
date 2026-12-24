"""Owned, lazy NTU service resources for one CLI or MCP application."""

import asyncio
from contextlib import AsyncExitStack, contextmanager
from threading import RLock

import anyio

from all_abt_ntu.shared.settings import resolved_settings, settings_scope


class Application:
    """Create service resources on first use and close only those created here."""

    def __init__(self):
        self._settings = resolved_settings()
        self._resources = {}
        self._lock = RLock()
        self._exit = AsyncExitStack()
        self._closing: asyncio.Task[None] | None = None

    def _get(self, name, factory, close=None, *, asynchronous=False):
        with self._lock:
            if self._closing is not None:
                raise RuntimeError("This application has already been closed.")
            if name not in self._resources:
                with settings_scope(self._settings):
                    resource = factory()
                if close is not None:
                    if asynchronous:
                        self._exit.push_async_callback(close, resource)
                    else:
                        self._exit.callback(close, resource)
                self._resources[name] = resource
            return self._resources[name]

    @contextmanager
    def operation(self):
        with settings_scope(self._settings):
            yield

    @property
    def chromium(self):
        from all_abt_ntu.shared.chromium import Chromium

        return self._get("chromium", Chromium, Chromium.close)

    @property
    def stars(self):
        from all_abt_ntu.services.stars.client.public import StarsClient

        return self._get("stars", StarsClient, StarsClient.close)

    @property
    def stars_planner(self):
        from all_abt_ntu.services.stars.wish.client import StarsPlannerClient

        return self._get(
            "stars_planner", lambda: StarsPlannerClient(self.stars_personal)
        )

    @property
    def mazemap(self):
        from all_abt_ntu.services.mazemap.client import MapClient

        return self._get("mazemap", MapClient, lambda client: client.http.close())

    @property
    def faculty(self):
        from all_abt_ntu.services.faculty.client import FacultyClient

        return self._get("faculty", FacultyClient, lambda client: client.http.close())

    @property
    def news(self):
        from all_abt_ntu.services.news.client import NewsClient

        return self._get("news", NewsClient, lambda client: client.http.close())

    @property
    def campus_services(self):
        from all_abt_ntu.services.campus.client import ServiceClient

        return self._get(
            "campus_services", ServiceClient, lambda client: client.http.close()
        )

    @property
    def library(self):
        from all_abt_ntu.services.library.client import LibraryClient

        return self._get("library", LibraryClient, lambda client: client.http.close())

    @property
    def library_facilities(self):
        from all_abt_ntu.services.library.facilities import FacilitiesClient

        return self._get(
            "library_facilities", FacilitiesClient, lambda client: client.http.close()
        )

    @property
    def library_session(self):
        from all_abt_ntu.services.library.facilities.session import FacilitySession

        return self._get(
            "library_session",
            lambda: FacilitySession(self.outlook_session, browser_owner=self.chromium),
            lambda session: session.close(),
        )

    @property
    def library_exam_papers(self):
        from all_abt_ntu.services.library.exam_papers import ExamPapersClient

        return self._get(
            "library_exam_papers",
            lambda: ExamPapersClient(self.outlook_session),
            ExamPapersClient.close,
            asynchronous=True,
        )

    @property
    def research(self):
        from all_abt_ntu.services.drntu.rest.client import RepositoryClient

        return self._get(
            "research", RepositoryClient, lambda client: client.http.close()
        )

    @property
    def research_oai(self):
        from all_abt_ntu.services.drntu.oai import OAIClient

        return self._get("research_oai", OAIClient, lambda client: client.close())

    @property
    def omnibus(self):
        from all_abt_ntu.services.omnibus.client import OmnibusClient

        return self._get("omnibus", OmnibusClient, lambda client: client.close())

    @property
    def careeraxis(self):
        from all_abt_ntu.services.careeraxis.client import CareerAxisClient

        return self._get(
            "careeraxis",
            lambda: CareerAxisClient(browser_owner=self.chromium),
            lambda client: client.session.close(),
        )

    @property
    def careeraxis_session(self):
        return self.careeraxis.session

    @property
    def learn_session(self):
        from all_abt_ntu.services.ntulearn.client import Session

        return self._get(
            "learn_session",
            lambda: Session(browser_owner=self.chromium),
            lambda session: session.close(),
            asynchronous=True,
        )

    @property
    def learn(self):
        from all_abt_ntu.services.ntulearn.client import LearnClient

        return self._get("learn", lambda: LearnClient(self.learn_session))

    @property
    def outlook_session(self):
        from all_abt_ntu.services.outlook.browser.session import OutlookSession

        return self._get(
            "outlook_session",
            lambda: OutlookSession(browser_owner=self.chromium),
            OutlookSession.close,
            asynchronous=True,
        )

    @property
    def outlook(self):
        from all_abt_ntu.services.outlook.client import OutlookClient

        return self._get("outlook", lambda: OutlookClient(self.outlook_session))

    @property
    def intranet(self):
        from all_abt_ntu.services.intranet.client import IntranetClient

        return self._get(
            "intranet",
            lambda: IntranetClient(self.outlook_session),
            lambda client: client.close(),
            asynchronous=True,
        )

    @property
    def inplace(self):
        from all_abt_ntu.services.inplace.client import InPlaceClient

        return self._get(
            "inplace",
            lambda: InPlaceClient(self.outlook_session),
            lambda client: client.close(),
            asynchronous=True,
        )

    @property
    def onestop_session(self):
        from all_abt_ntu.services.onestop.session import OneStopSession

        return self._get(
            "onestop_session",
            lambda: OneStopSession(self.outlook_session, browser_owner=self.chromium),
            lambda session: session.close(),
        )

    @property
    def onestop(self):
        from all_abt_ntu.services.onestop.client import OneStopClient

        return self._get("onestop", lambda: OneStopClient(self.onestop_session))

    @property
    def onestop_forms(self):
        from all_abt_ntu.services.onestop.services.forms import FormService

        return self._get("onestop_forms", lambda: FormService(self.onestop_session))

    @property
    def onestop_tickets(self):
        from all_abt_ntu.services.onestop.services.tickets import TicketService

        return self._get(
            "onestop_tickets", lambda: TicketService(self.onestop_session, self.onestop)
        )

    @property
    def onestop_files(self):
        from all_abt_ntu.services.onestop.attachments import AttachmentService

        return self._get(
            "onestop_files",
            lambda: AttachmentService(self.onestop_session, self.onestop_tickets),
        )

    @property
    def onestop_portal(self):
        from all_abt_ntu.services.onestop.services.portal import PortalService

        return self._get("onestop_portal", lambda: PortalService(self.onestop_session))

    @property
    def onestop_appointments(self):
        from all_abt_ntu.services.onestop.services.appointments import (
            AppointmentService,
        )

        return self._get(
            "onestop_appointments",
            lambda: AppointmentService(self.onestop_session, self.onestop_forms),
        )

    @property
    def stars_personal(self):
        from all_abt_ntu.services.stars.wish.session import WishSessionManager

        return self._get(
            "stars_personal",
            lambda: WishSessionManager(browser_owner=self.chromium),
            lambda session: session.close(),
        )

    async def close(self) -> None:
        with self._lock:
            if self._closing is None:
                self._closing = asyncio.create_task(self._exit.aclose())
            closing = self._closing
        with anyio.CancelScope(shield=True):
            try:
                await asyncio.shield(closing)
            except asyncio.CancelledError:
                await closing
                raise
