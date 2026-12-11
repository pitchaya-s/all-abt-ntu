"""Dashboard and payment handoffs exposed by the portal."""

from typing import Annotated
from pydantic import Field
from ..models import ID, Limit, Offset

from urllib.parse import urlencode

from ..browser import commit, evaluate, picker_query
from ..models import (
    Dashboard,
    NamedValue,
    OneStopError,
    PaymentHandoff,
    PaymentServiceDetails,
    PortalRecord,
    PortalRecords,
)
from ..parser import pagination, safe_url, sys_id
from ..session import PORTAL


def record(record_id, title, url=None, **fields):
    return PortalRecord(
        record_id=record_id,
        title=str(title),
        url=safe_url(url) if url else None,
        fields=[
            NamedValue(
                name=k,
                label=k.replace("_", " ").title(),
                value=str(v) if v is not None else None,
            )
            for k, v in fields.items()
        ],
    )


class PortalService:
    def __init__(self, session):
        self.session = session

    def dashboard(self) -> Dashboard:
        "Read your One Stop homepage: announcements, pending actions with due dates and payment links, upcoming appointments and popular links. The homepage may show only the first entries of each group."
        return self.session.workflow(self._dashboard)

    def _dashboard(self, session, revision):
        snapshot = session.read("__home__", refresh=True)
        data = evaluate(
            session._page,
            r"""
          const find=id=>scopes.find(s=>s.widget.id===id);
          return {
            announcements:(find('ntu_student_announcement')?.c.announcements||[])
              .map(x=>pick(x,['id','title','summary','targetLink'])),
            actions:(find('ntu_my_action')?.data.gbi||[])
              .map(x=>pick(x,['sys_id','servicetype','short_description','dueD','u_payment_url'])),
            appointments:(find('ntu_upcoming_appointment')?.data.app||[])
              .map(x=>pick(x,['sys_id','number','newstartwindow','location'])),
            links:(find('ntu_student_popular_item_list')?.data.recentItems||[])
              .map(x=>pick(x,['sys_id','name','type','page']))};
        """,
        )
        return Dashboard(
            **snapshot.metadata(),
            announcements=[
                record(
                    x.get("id"),
                    x["title"],
                    x.get("targetLink"),
                    summary=x.get("summary"),
                )
                for x in data["announcements"]
            ],
            actions=[
                record(
                    x.get("sys_id"),
                    x.get("servicetype") or x.get("short_description") or "Action",
                    x.get("u_payment_url"),
                    due_date=x.get("dueD"),
                )
                for x in data["actions"]
            ],
            appointments=[
                record(
                    x.get("sys_id"),
                    x.get("number") or "Appointment",
                    start=x.get("newstartwindow"),
                    location=x.get("location"),
                )
                for x in data["appointments"]
            ],
            popular_links=[self._popular(x) for x in data["links"]],
        )

    def _popular(self, x):
        url = x.get("page")
        if x.get("type") == "kb_article":
            url = (
                PORTAL
                + "?"
                + urlencode({"id": "kb_article_view", "sys_kb_id": sys_id(x["sys_id"])})
            )
        elif x.get("type") == "catalog_item":
            url = (
                PORTAL
                + "?"
                + urlencode(
                    {
                        "id": x.get("page") or "sc_cat_item",
                        "sys_id": sys_id(x["sys_id"]),
                    }
                )
            )
        return record(x.get("sys_id"), x.get("name") or "Portal link", url)

    def list_payment_services(
        self,
        query: Annotated[str, Field(max_length=100)] = "",
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> PortalRecords:
        "Search/browse services in the student's native payment directory, preserving its active/category/access filter. Use leading * for substring search. Does not create a payment or charge anything."
        return self.session.workflow(self._list_payment_services, query, limit, offset)

    def _payment_choices(self, session, query):
        choices, page = [], 1
        while page <= 10:
            result = picker_query(
                session._page,
                "const element=document.querySelector('[field=\"service\"]');",
                query,
                page,
            )
            choices.extend(result["choices"])
            if not result["more"]:
                return choices, True
            page += 1
        return choices, False

    def _list_payment_services(self, session, revision, query, limit, offset):
        snapshot = session.read("ntu_adhoc_payment", refresh=True)
        choices, complete = self._payment_choices(session, query)
        records = [record(sys_id(c["value"]), c["label"]) for c in choices]
        return PortalRecords(
            **snapshot.metadata(),
            **pagination(
                len(records),
                len(records) if complete else None,
                complete,
                offset,
                limit,
            ),
            records=records[offset : offset + limit],
        )

    def _select_payment(self, session, service_id):
        snapshot = session.read("ntu_adhoc_payment", refresh=True)
        choices, _ = self._payment_choices(session, "")
        choice = next((c for c in choices if c["value"] == service_id), None)
        if choice is None:
            raise OneStopError(
                "This payment service is not in your visible payment directory."
            )
        data = evaluate(
            session._page,
            r"""
          const s=scope('adhoc-payment'); s.service.value=args;
          s.c.data.id=args; s.c.data.action='noupdate'; await s.server.update();
          return {service_id:s.data.serviceId,fixed:s.data.isFixedAmt===true,amount:s.data.amt};
        """,
            service_id,
            asynchronous=True,
        )
        if data["service_id"] != service_id:
            raise OneStopError("The portal returned a different payment service.")
        return PaymentServiceDetails(
            **snapshot.metadata(),
            service_id=service_id,
            title=choice["label"],
            fixed_amount=str(data["amount"]) if data["fixed"] else None,
        )

    def get_payment_service(self, service_id: ID) -> PaymentServiceDetails:
        "Read a visible payment service's native fixed-amount information. The ID must appear in your payment directory. Variable amounts are completed at the separate payment gateway."
        return self.session.workflow(
            lambda s, r, i: self._select_payment(s, i), sys_id(service_id)
        )

    def prepare_payment(self, service_id: ID) -> PaymentHandoff:
        "Ask One Stop to prepare a checkout link for a visible payment service. Returns the native HTTPS gateway URL for the user to open and complete. Does not enter bank/card credentials, authenticate with a bank, or confirm a charge."
        return self.session.workflow(self._prepare_payment, sys_id(service_id))

    def _prepare_payment(self, session, revision, service_id):
        info = self._select_payment(session, service_id)
        url = commit(
            session,
            revision,
            lambda: evaluate(
                session._page,
                r"""
          const s=scope('adhoc-payment'); s.c.data.action='update'; await s.server.update();
          return String(s.c.data.paymentURL||'');
        """,
                asynchronous=True,
            ),
        )
        url = safe_url(url)
        if not url or not url.startswith("https://"):
            raise OneStopError(
                "The portal did not provide a valid payment checkout URL. Inspect the payment page before retrying."
            )
        return PaymentHandoff(service_id=service_id, title=info.title, checkout_url=url)
