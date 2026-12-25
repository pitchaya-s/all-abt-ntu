"""Native appointment availability and catalog-based booking."""

from typing import Annotated
from pydantic import Field
from ..models import ActionResult, Token

from datetime import datetime, timezone
import secrets

from ..browser import evaluate
from .forms import draft_for, preview
from ..models import (
    AppointmentSlot,
    AppointmentSlots,
    OneStopError,
)


class AppointmentService:
    def __init__(self, session, forms):
        self.session, self.forms = session, forms

    def _rules(self, draft):
        """Read the booking rules of the draft's enabled appointment selector."""
        data = evaluate(
            draft.page,
            r"""
          const s=scopes.find(s=>s.widget.id==='sn-appointment-booking-select');
          if(!s)return {enabled:false};
          const d=s.c.data.config?.service_config||{};
          return {enabled:s.c.isConfigValid===true,
            duration:d.appointment_duration,days:d.future_bookable_max_days,weekdays:d.bookable_days};
        """,
        )
        if not data["enabled"]:
            raise OneStopError(
                "This draft does not contain an enabled native appointment selector."
            )
        return {
            "duration_minutes": int(data["duration"]) if data.get("duration") else None,
            "future_bookable_days": int(data["days"]) if data.get("days") else None,
            "bookable_weekdays": str(data["weekdays"])
            if data.get("weekdays")
            else None,
        }

    def _calendar(self, draft):
        exists = draft.page.locator("sn-app-booking-availibility").count()
        if not exists:
            evaluate(
                draft.page,
                "const s=scope('sn-appointment-booking-select'); if(!s.c.isConfigValid)throw new Error('Booking not enabled');s.openAppBookingModal();return true;",
            )
            draft.page.locator("sn-app-booking-availibility").wait_for(
                state="attached", timeout=20000
            )
        # The element is in the page before its widget has loaded the settings that
        # a lookup needs, so the first lookup on a draft could fail.
        draft.page.wait_for_function(
            """() => angular.element(document.querySelector('sn-app-booking-availibility'))
              .isolateScope()?.config""",
            timeout=20000,
        )
        draft.page.wait_for_load_state("networkidle", timeout=20000)

    def slots(
        self,
        draft_id: Token,
        date: Annotated[str, Field(pattern="^\\d{4}-\\d{2}-\\d{2}$")],
    ) -> AppointmentSlots:
        "Read available appointment windows for one day on a local draft of an appointment form, using the draft's current location/contact/reason answers. Also reports the booking rules: slot length, how many days ahead can be booked and which weekdays (1 = Monday). Pass a slot_id to book_appointment. Slot IDs are bound to this draft's latest lookup. No time is reserved; availability can change until booking."
        try:
            if datetime.strptime(date, "%Y-%m-%d").date().isoformat() != date:
                raise ValueError
        except (ValueError, TypeError):
            raise OneStopError("Provide an appointment date as YYYY-MM-DD.") from None
        return self.session.workflow(self._slots, draft_id, date)

    def _slots(self, session, revision, draft_id, day):
        draft = draft_for(session, revision, draft_id)
        rules = self._rules(draft)
        self._calendar(draft)
        result = evaluate(
            draft.page,
            r"""
          const e=document.querySelector('sn-app-booking-availibility');
          const s=angular.element(e).isolateScope(), injector=angular.element(document.body).injector();
          const util=injector.get('appointmentBookingUtil');
          const zone=util.getMomentTimeZone(s.config.uiRenderTz);
          const start=moment.tz(args+' 00:00:00',zone), end=start.clone().endOf('day');
          const response=await injector.get('appointmentBooking').getAppointments(start.toISOString(),end.toISOString(),s.config,false);
          if(!response||!Array.isArray(response.availability))throw new Error('Availability response missing');
          s.config.time_zone=response.time_zone;s.config.time_zone_display_value=response.time_zone_display_value;
          return {timezone:response.time_zone,display_timezone:response.time_zone_display_value,
            slots:response.availability.filter(w=>w.available===true).map(w=>({
              start:w.start_date_display,end:w.end_date_display,available:w.available,
              actualStart:w.start_date,actualEnd:w.end_date,workDuration:w.workDuration,
              averageTravelDuration:w.averageTravelDuration,actualStartUTC:w.start_dateUTC,
              actualEndUTC:w.end_dateUTC,timezone:response.time_zone}))};
        """,
            day,
            asynchronous=True,
        )
        draft.slots.clear()
        draft.appointment_selected = False
        slots = []
        for window in result["slots"]:
            token = secrets.token_urlsafe(18)
            draft.slots[token] = {
                "window": window,
                "display_timezone": result.get("display_timezone"),
            }
            slots.append(
                AppointmentSlot(
                    slot_id=token,
                    start=window["actualStart"],
                    end=window["actualEnd"],
                    start_utc=window.get("actualStartUTC"),
                    end_utc=window.get("actualEndUTC"),
                    label=str(window.get("start") or window["actualStart"])
                    + " – "
                    + str(window.get("end") or window["actualEnd"]),
                )
            )
        return AppointmentSlots(
            draft_id=draft_id,
            date=day,
            timezone=result.get("timezone"),
            **rules,
            slots=slots,
            retrieved_at=datetime.now(timezone.utc),
        )

    def _select(self, session, revision, draft_id, slot_id):
        draft = draft_for(session, revision, draft_id)
        slot = draft.slots.get(slot_id)
        if slot is None:
            raise OneStopError(
                "This slot is not from the draft's latest availability lookup. Search availability again."
            )
        self._calendar(draft)
        draft.edit_revision += 1
        draft.appointment_selected = False
        evaluate(
            draft.page,
            r"""
          const element=document.querySelector('sn-app-booking-availibility');
          const a=angular.element(element).isolateScope();
          const injector=angular.element(document.body).injector(), util=injector.get('appointmentBookingUtil');
          const w=args.window;
          w.localizedSelectedWindow={time_zone_display_value:args.display_timezone,
            ...util.localizeSelectedWindow(w,a.config.locale_language,a.config.userDateFormatOptions,a.config.userTimeFormatOptions)};
          injector.get('$rootScope').$broadcast('appt.booking.selected.window',{selectedWindow:w,ruleId:a.config.ruleId});
          const s=scope('sn-appointment-booking-select');s.c.cancel();return true;
        """,
            slot,
        )
        draft.page.wait_for_load_state("networkidle", timeout=20000)
        draft.appointment_selected = True
        return preview(draft)

    def book(self, draft_id: Token, slot_id: Token) -> ActionResult:
        "Book an appointment: select a slot from get_appointment_slots on the prepared draft and submit the draft once. Complete all mandatory questions first. Reusing a completed draft returns its receipt. Check the portal before retrying an uncertain booking."
        return self.session.workflow(self._book, draft_id, slot_id)

    def _book(self, session, revision, draft_id, slot_id):
        draft = draft_for(session, revision, draft_id, editable=False)
        if draft.state == "submitted" and draft.receipt:
            return draft.receipt.model_copy(update={"outcome": "unchanged"})
        self._select(session, revision, draft_id, slot_id)
        return self.forms._submit(session, revision, draft_id)
