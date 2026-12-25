"""Native widget contracts exercised in Chromium, with no external requests."""

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from importlib.util import find_spec
from pathlib import Path
import os
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from all_abt_ntu.services.onestop.services.appointments import AppointmentService
from all_abt_ntu.services.onestop.attachments import (
    AttachmentService,
    FileContext,
    upload_file,
)
from all_abt_ntu.services.onestop.browser import commit
from all_abt_ntu.services.onestop.services.forms import (
    Draft,
    FormService,
    apply_values,
    draft_for,
    preview,
)
from all_abt_ntu.services.onestop.models import OneStopError
from all_abt_ntu.services.onestop.services.portal import PortalService
from all_abt_ntu.services.onestop.session import BASE, OneStopSession, PortalPage
from all_abt_ntu.services.onestop.services.tickets import TicketContext, TicketService
from tests.shared.browser import launch_chromium
from tests.shared.credential_fixtures import stored_credentials
from tests.shared.microsoft.fake_session import FakeMicrosoftSession


ITEM, RECORD, COMMENT = "a" * 32, "b" * 32, "c" * 32


class LocalSession:
    def __init__(self, page=None):
        self._page = page
        self._cache = {"old": "data"}
        self._drafts = {}
        self.before_write = Mock()
        self.snapshot = PortalPage(
            {
                "article": {
                    "isValid": True,
                    "knowledgeExists": True,
                    "article_sys_id": ITEM,
                }
            },
            datetime.now(timezone.utc),
            BASE + "/ntussp",
            "revision",
        )

    def workflow(self, fn, *args):
        return fn(self, "revision", *args)

    def read(self, *args, **kwargs):
        return self.snapshot


class SubmissionTests(unittest.TestCase):
    def test_ticket_context_accepts_verified_child_on_parent_page_only(self):
        parent = "d" * 32
        details = SimpleNamespace(
            records=[SimpleNamespace(record_id=RECORD, record_type="sc_req_item")],
            request=SimpleNamespace(record_type="sc_request"),
            source_url=BASE + "/ntussp?id=sc_request",
        )
        reader = Mock()
        reader.get_my_request.return_value = details
        session = Mock()
        session.read.return_value = SimpleNamespace(
            revision="revision",
            data={
                "ticket_fields": {
                    "canRead": True,
                    "sys_id": RECORD,
                    "table": "sc_req_item",
                }
            },
        )
        service = TicketService(session, reader)
        with patch(
            "all_abt_ntu.services.onestop.services.tickets.evaluate", return_value={}
        ):
            context = service.context(session, "revision", parent)
        self.assertEqual(context.record_id, RECORD)
        self.assertEqual(session.read.call_count, 1)
        self.assertEqual(session.read.call_args.args[1]["sys_id"], parent)

        session.reset_mock()
        session.read.return_value.data["ticket_fields"]["sys_id"] = ITEM
        with self.assertRaisesRegex(OneStopError, "did not verify"):
            service.context(session, "revision", parent)
        self.assertEqual(session.read.call_count, 2)

    def test_commit_checks_identity_and_sanitizes_uncertain_single_attempt(self):
        s = LocalSession()
        fn = Mock(side_effect=RuntimeError("private-cookie-and-password"))
        with self.assertRaisesRegex(OneStopError, "may have completed") as error:
            commit(s, "revision", fn)
        self.assertNotIn("private-cookie", str(error.exception))
        fn.assert_called_once()
        s.before_write.assert_called_once_with("revision")
        self.assertFalse(s._cache)
        s.before_write.side_effect = OneStopError("account changed")
        with self.assertRaisesRegex(OneStopError, "account changed"):
            commit(s, "revision", fn)
        self.assertEqual(fn.call_count, 1)

    def test_session_nested_workflows_do_not_deadlock_and_rotation_clears_handles(self):
        s = OneStopSession(FakeMicrosoftSession())
        self.addCleanup(s.close)
        with stored_credentials():
            s._run(s._credentials)
            s._verified = True
            result = s.workflow(
                lambda session, revision: session.workflow(
                    lambda same, rev: rev == revision
                )
            )
            self.assertTrue(result)
            s._drafts["old"] = object()
            with stored_credentials("other-account"):
                s.status()
            self.assertFalse(s._drafts or s._verified)

    def form(self):
        page = Mock(url=BASE + "/ntussp")
        s = LocalSession(page)
        d = Draft(
            "draft-token-with-entropy",
            ITEM,
            "revision",
            page,
            datetime.now(timezone.utc) + timedelta(minutes=15),
            time.monotonic() + 900,
        )
        s._drafts[d.draft_id] = d
        info = SimpleNamespace(
            available_actions=["submit"], ready=True, source_url=page.url
        )
        return s, d, info

    def test_request_receipt_prevents_duplicate_submission_even_after_redirect(self):
        s, d, info = self.form()
        response = Mock(status=201)
        response.body.return_value = b"{}"
        response.json.return_value = {"result": {"sys_id": RECORD, "number": "REQ123"}}
        d.page.expect_response.return_value = nullcontext(
            SimpleNamespace(value=response)
        )
        with (
            patch(
                "all_abt_ntu.services.onestop.services.forms.preview", return_value=info
            ),
            patch("all_abt_ntu.services.onestop.services.forms.evaluate") as native,
        ):
            service = FormService(s)
            receipt = service.submit(d.draft_id)
            self.assertEqual(receipt.resource_id, RECORD)
            self.assertTrue(receipt.verified)
            d.page.url = "https://external.invalid/confirmation"
            self.assertEqual(service.submit(d.draft_id).outcome, "unchanged")
            native.assert_called_once()

    def test_uncertain_request_blocks_retry_and_native_required_fields_block_write(
        self,
    ):
        s, d, info = self.form()
        info.ready = False
        with patch(
            "all_abt_ntu.services.onestop.services.forms.preview", return_value=info
        ):
            self.assertEqual(
                FormService(s).submit(d.draft_id).outcome, "requires_user_action"
            )
            s.before_write.assert_not_called()
        info.ready = True
        d.page.expect_response.return_value = nullcontext(
            SimpleNamespace(value=Mock(status=500))
        )
        with (
            patch(
                "all_abt_ntu.services.onestop.services.forms.preview", return_value=info
            ),
            patch("all_abt_ntu.services.onestop.services.forms.evaluate") as native,
        ):
            self.assertEqual(FormService(s).submit(d.draft_id).outcome, "uncertain")
            with self.assertRaisesRegex(OneStopError, "uncertain"):
                FormService(s).submit(d.draft_id)
            native.assert_called_once()

    def test_expired_draft_closes_tab_and_wrong_identity_never_accesses_it(self):
        s, d, _ = self.form()
        with self.assertRaisesRegex(OneStopError, "current account"):
            draft_for(s, "other", d.draft_id)
        d.deadline = 0
        with self.assertRaisesRegex(OneStopError, "expired"):
            draft_for(s, "revision", d.draft_id)
        d.page.close.assert_called_once()
        self.assertFalse(s._drafts)


@unittest.skipUnless(
    find_spec("playwright"), "Optional personal extra is not installed"
)
class NativeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        cls.pw = sync_playwright().start()
        try:
            cls.browser = launch_chromium(cls.pw)
        except Exception:
            cls.pw.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.context.route(
            "**/*",
            lambda route: route.fulfill(
                status=200, body="<body></body>", content_type="text/html"
            ),
        )
        self.page = self.context.new_page()
        self.page.goto(BASE + "/ntussp")
        self.session = LocalSession(self.page)
        self.page.evaluate("""() => {
          window.calls=[];window.widgets=[];window.services={};window.extra={};
          window.install=(id,data={},c={},name=id)=>{
            const e=document.createElement('div');e.setAttribute('widget','widget');e.setAttribute('data','data');
            const s={widget:{id,name},data,c,$evalAsync:()=>{},server:{
              get:async payload=>{calls.push(payload);return {data:{response:{sys_id:'c'.repeat(32)},success:true,feedbackSuccess:true,responseMessage:'OK',isFavorite:true}};},
              update:async()=>{calls.push(JSON.parse(JSON.stringify(s.data)));return s.data;}}};
            e.native=s;document.body.appendChild(e);widgets.push(s);return s;
          };
          window.angular={element:e=>({scope:()=>e.native,isolateScope:()=>e.native,
            injector:()=>({get:name=>name==='$sce'?{valueOf:v=>v}:services[name]})})};
        }""")

    def tearDown(self):
        self.context.close()

    def calls(self):
        return self.page.evaluate("calls")

    def form(self):
        self.page.evaluate("""() => {
          const f=install('ntu-widget-sc-cat-item-v2',{sc_cat_item:{sys_id:'a'.repeat(32),name:'Test',can_view:true,_fields:{
            kind:{name:'kind',label:'Kind',type:'string',visible:true,mandatory:true,value:''},
            detail:{name:'detail',label:'Detail',type:'string',visible:false,value:'private-default'},
            locked:{name:'locked',label:'Locked',type:'string',visible:true,readonly:true,value:'private-default'},
            secret:{name:'secret',label:'Secret',type:'password',visible:true,value:'private-default'}
          }},sys_properties:{cartEnabled:true}},
            {allowOrder:()=>true,showOrderNowButton:()=>true,showAddCartBtn:()=>true,showAddToWishlist:()=>false,showAttachments:()=>true});
          const g={getUniqueValue:()=>f.data.sc_cat_item.sys_id,getValue:n=>f.data.sc_cat_item._fields[n].value,
            setValue:(n,v)=>{f.data.sc_cat_item._fields[n].value=v;if(n==='kind')f.data.sc_cat_item._fields.detail.visible=true;}};
          const e=document.createElement('div');e.setAttribute('form-model','data.sc_cat_item');e.setAttribute('mandatory','c.mandatory');
          e.native={formModel:f.data.sc_cat_item,getGlideForm:()=>g};document.body.appendChild(e);
        }""")
        draft = Draft(
            "synthetic-draft-token",
            ITEM,
            "revision",
            self.page,
            datetime.now(timezone.utc) + timedelta(minutes=15),
            time.monotonic() + 900,
        )
        self.session._drafts[draft.draft_id] = draft
        return FormService(self.session), draft

    def test_form_changes_respect_visibility_readonly_passwords_and_hide_defaults(self):
        _, d = self.form()
        info = preview(d)
        self.assertFalse(info.ready)
        self.assertNotIn("private-default", info.model_dump_json())
        self.assertNotIn("secret", [f.name for f in info.fields])
        info = apply_values(d, {"detail": "answer", "kind": "new"})
        self.assertTrue(info.ready)
        self.assertEqual(
            next(f.value for f in info.fields if f.name == "detail"), "answer"
        )
        for field in ("locked", "secret", "unknown"):
            with self.assertRaises(OneStopError):
                apply_values(d, {field: "forbidden"})

    def test_a_draft_opens_after_one_stop_ended_the_session(self):
        body = """<script>logged_in = %s; angular = {element: () => ({isolateScope:
          () => ({formModel: {sys_id: 'x'}, getGlideForm: () => ({})})})}</script>
          <div form-model mandatory></div>"""
        session = self.session
        session.signed_in = False
        session._context = self.context
        self.context.unroute("**/*")
        self.context.route(
            "**/*",
            lambda route: route.fulfill(
                status=200,
                body=body % str(session.signed_in).lower(),
                content_type="text/html",
            ),
        )

        def renew():
            session.signed_in = True

        session.renew = Mock(side_effect=renew)
        session.logged_in = lambda page: page.evaluate(OneStopSession._ready)
        prepared = object()
        with patch(
            "all_abt_ntu.services.onestop.services.forms.apply_values",
            return_value=prepared,
        ):
            self.assertIs(FormService(session).prepare(ITEM), prepared)
            session.renew.assert_called_once_with()
            # A session that still works is left alone.
            FormService(session).prepare(ITEM)
        session.renew.assert_called_once_with()
        self.assertEqual(len(session._drafts), 2)

    def test_partial_form_edit_disposes_draft_before_it_can_be_submitted(self):
        service, draft = self.form()
        service.get(draft.draft_id)
        with self.assertRaisesRegex(OneStopError, "unknown, read-only"):
            service.update(draft.draft_id, {"unknown": "rejected"})
        service.get(draft.draft_id)
        with self.assertRaisesRegex(OneStopError, "Prepare a new draft"):
            service.update(draft.draft_id, {"kind": "changed", "unknown": "rejected"})
        self.assertTrue(self.page.is_closed())
        for action in (service.get, service.submit):
            with self.assertRaisesRegex(OneStopError, "unavailable"):
                action(draft.draft_id)
        self.session.before_write.assert_not_called()

    def test_submission_detects_native_change_to_omitted_defaults(self):
        service, draft = self.form()
        service.get(draft.draft_id)
        original_fingerprint = draft.form_fingerprint
        self.page.evaluate(
            "widgets[0].data.sc_cat_item._fields.locked.value='new-private-default'"
        )
        for _ in range(2):
            with self.assertRaisesRegex(OneStopError, "draft changed"):
                service.submit(draft.draft_id)
        updated = service.get(draft.draft_id)
        self.assertNotEqual(original_fingerprint, draft.form_fingerprint)
        self.assertNotIn("private-default", updated.model_dump_json())
        self.session.before_write.assert_not_called()

    def test_native_submission_rechecks_answers_when_triggering_write(self):
        service, draft = self.form()
        service.update(draft.draft_id, {"kind": "ready"})
        path = f"/items/{ITEM}/submit_producer"
        self.context.route(
            "**" + path,
            lambda route: route.fulfill(
                status=201, json={"result": {"sys_id": RECORD}}
            ),
        )
        self.page.evaluate(
            "path => {widgets[0].triggerOnSubmit=()=>{calls.push('submit');fetch(path,{method:'POST'});};}",
            path,
        )
        self.session.before_write.side_effect = lambda revision: self.page.evaluate(
            "widgets[0].data.sc_cat_item._fields.locked.value='new-private-default'"
        )
        with self.assertRaisesRegex(OneStopError, "draft changed"):
            service.submit(draft.draft_id)
        self.assertFalse(self.calls())
        self.session.before_write.side_effect = None
        service.get(draft.draft_id)
        self.assertEqual(service.submit(draft.draft_id).resource_id, RECORD)
        self.assertEqual(self.calls(), ["submit"])

    def test_ticket_activity_omits_work_notes_and_guards_state_actions(self):
        self.page.evaluate("""() => {
          install('ntu_ticket_conversations',{canRead:true,sys_id:'b'.repeat(32),mergedEntries:[
            {sys_id:'c'.repeat(32),element:'comments',value:'<p>Visible</p>'},
            {sys_id:'d'.repeat(32),element:'work_notes',value:'private-internal'}]});
          install('reopen-incident',{});
        }""")
        service = TicketService(self.session, Mock())
        context = TicketContext(
            self.session.snapshot,
            RECORD,
            "incident",
            {"actions": ["reopen"], "can_reply": False, "can_upload": False},
        )
        with patch.object(service, "context", return_value=context):
            activity = service.activity(RECORD)
            self.assertEqual(len(activity.entries), 1)
            self.assertNotIn("private", activity.model_dump_json())
            for fn in (
                lambda: service.reply(RECORD, "Reply"),
                lambda: service.take_action(RECORD, "close"),
            ):
                with self.assertRaises(OneStopError):
                    fn()
            self.assertFalse(self.calls())
            service.take_action(RECORD, "reopen")
            self.assertEqual(self.calls()[-1]["action"], "re-open")

    def test_ticket_reply_requires_a_new_matching_comment_id(self):
        new_id = "d" * 32
        self.page.evaluate(
            """newId => {
          const old={sys_id:'c'.repeat(32),element:'comments',value:'<p>Repeated text</p>'};
          const s=install('ntu_ticket_conversations',{canRead:true,sys_id:'b'.repeat(32),
            mergedEntries:[],stream:{entries:[old]}});
          s.server.update=async()=>{
            calls.push({text:s.data.journalEntry,field:s.data.journalEntryField});
            const entries=[old];
            if(calls.length===2) entries.push({...old,sys_id:newId});
            return {stream:{entries}};
          };
        }""",
            new_id,
        )
        service = TicketService(self.session, Mock())
        context = TicketContext(
            self.session.snapshot, RECORD, "incident", {"can_reply": True}
        )
        with patch.object(service, "context", return_value=context):
            first = service.reply(RECORD, "Repeated text")
            self.assertEqual(first.outcome, "uncertain")
            self.assertFalse(first.verified)
            second = service.reply(RECORD, "Repeated text")
            self.assertEqual(second.outcome, "completed")
            self.assertEqual(second.resource_id, new_id)
            self.assertTrue(second.verified)
        self.assertEqual(
            self.calls(), [{"text": "Repeated text", "field": "comments"}] * 2
        )

    def test_appointment_slots_report_rules_and_booking_needs_the_latest_lookup(self):
        self.page.evaluate("""() => {
          const item=install('ntu-widget-sc-cat-item-v2',{sc_cat_item:{sys_id:'a'.repeat(32),name:'Book',can_view:true,_fields:{}},sys_properties:{}},
            {allowOrder:()=>true,showOrderNowButton:()=>true,showAddCartBtn:()=>false,showAddToWishlist:()=>false,showAttachments:()=>false});
          const e=document.createElement('div');e.setAttribute('form-model','data.sc_cat_item');e.setAttribute('mandatory','c.mandatory');
          e.native={formModel:item.data.sc_cat_item,getGlideForm:()=>({getUniqueValue:()=>item.data.sc_cat_item.sys_id})};document.body.appendChild(e);
          const selector=install('sn-appointment-booking-select',{config:{service_config:{appointment_duration:'15',future_bookable_max_days:'14'}}},
            {isConfigValid:true,isAppointmentMandatory:true,cancel:()=>calls.push({action:'close_local_modal'})});
          selector.c.data=selector.data;selector.isAppointmentMandatoryFilled=()=>window.selected===true;
          // The portal attaches the calendar before its widget is ready.
          const calendar=document.createElement('sn-app-booking-availibility');document.body.appendChild(calendar);
          setTimeout(()=>{calendar.native={config:{uiRenderTz:'Singapore'}};},1500);
          services.appointmentBookingUtil={getMomentTimeZone:()=> 'Asia/Singapore',localizeSelectedWindow:()=>({start:'09:00',end:'09:15'})};
          services.appointmentBooking={getAppointments:async(start,end,config,next)=>{calls.push({action:'availability',start,end,next});return {
            time_zone:'Singapore',time_zone_display_value:'SGT',availability:[{available:true,start_date:'2030-01-02 09:00:00',
              end_date:'2030-01-02 09:15:00',start_dateUTC:'2030-01-02 01:00:00',end_dateUTC:'2030-01-02 01:15:00'}]};}};
          services['$rootScope']={$broadcast:(name,payload)=>{window.selected=true;calls.push({action:name,payload});}};
          window.moment={tz:()=>({toISOString:()=> '2030-01-02T00:00:00+08:00',clone:()=>({endOf:()=>({toISOString:()=> '2030-01-02T23:59:59+08:00'})})})};
        }""")
        d = Draft(
            "appointment-draft-token",
            ITEM,
            "revision",
            self.page,
            datetime.now(timezone.utc) + timedelta(minutes=15),
            time.monotonic() + 900,
        )
        self.session._drafts[d.draft_id] = d
        forms = FormService(self.session)
        service = AppointmentService(self.session, forms)
        first = service.slots(d.draft_id, "2030-01-02")
        latest = service.slots(d.draft_id, "2030-01-02")
        self.assertEqual(
            (latest.duration_minutes, latest.future_bookable_days), (15, 14)
        )
        with self.assertRaisesRegex(OneStopError, "latest availability"):
            service.book(d.draft_id, first.slots[0].slot_id)
        self.session.before_write.assert_not_called()
        self.assertEqual(latest.slots[0].start, "2030-01-02 09:00:00")
        selected = service._select(
            self.session, "revision", d.draft_id, latest.slots[0].slot_id
        )
        self.assertTrue(selected.ready)
        self.assertTrue(d.appointment_selected)
        self.assertEqual(self.calls()[-2]["action"], "appt.booking.selected.window")
        self.session.before_write.assert_not_called()
        forms.update(d.draft_id, {})
        self.assertFalse(d.slots or d.appointment_selected)
        with self.assertRaisesRegex(OneStopError, "latest availability"):
            service.book(d.draft_id, latest.slots[0].slot_id)

    def test_payment_selection_is_directory_scoped_and_checkout_is_a_handoff(self):
        self.page.evaluate("""() => {
          const s=install('adhoc-payment',{});s.c.data=s.data;s.service={value:''};
          s.server.update=async()=>{calls.push({action:s.data.action});if(s.data.action==='noupdate'){
            s.data.serviceId=s.data.id;s.data.isFixedAmt=true;s.data.amt='10.00';
          }else{s.data.paymentURL='https://payments.example.edu/checkout';}return s.data;};
          const e=document.createElement('input');e.setAttribute('field','service');document.body.appendChild(e);
          window.jQuery=e=>({data:()=>({opts:{query:({callback})=>callback({results:[{sys_id:'a'.repeat(32),text:'Test fee'}],more:false}),
            id:r=>r.sys_id,formatSelection:r=>r.text}})});
        }""")
        service = PortalService(self.session)
        with self.assertRaisesRegex(OneStopError, "visible payment directory"):
            service.prepare_payment(RECORD)
        self.assertFalse(self.calls())
        self.assertEqual(service.get_payment_service(ITEM).fixed_amount, "10.00")
        self.session.before_write.assert_not_called()
        handoff = service.prepare_payment(ITEM)
        self.assertTrue(handoff.requires_browser_completion)
        self.assertEqual(self.calls()[-1], {"action": "update"})
        self.assertEqual(handoff.checkout_url, "https://payments.example.edu/checkout")

    def test_reference_search_preserves_native_picker_and_refuses_encoded_queries(self):
        self.page.evaluate("""() => {
          install('ntu-widget-sc-cat-item-v2',{sc_cat_item:{_fields:{reason:{name:'reason',visible:true,type:'reference'}}}});
          const e=document.createElement('input');e.id='sp_formfield_reason';document.body.appendChild(e);
          window.jQuery=e=>({data:()=>({opts:{query:({term,page,callback})=>{calls.push({term,page});callback({results:[{sys_id:'b'.repeat(32),text:'<b>Reason</b>'}],more:false});},
            id:r=>r.sys_id,formatSelection:r=>r.text}})});
        }""")
        d = Draft(
            "reference-draft-token",
            ITEM,
            "revision",
            self.page,
            datetime.now(timezone.utc) + timedelta(minutes=15),
            time.monotonic() + 900,
        )
        self.session._drafts[d.draft_id] = d
        service = FormService(self.session)
        found = service.search_references(d.draft_id, "reason", "*Help")
        self.assertEqual(found.choices[0].label, "Reason")
        self.assertEqual(self.calls(), [{"term": "*Help", "page": 1}])
        for query in ("x^ORactive=false", "x\n"):
            with self.assertRaises(OneStopError):
                service.search_references(d.draft_id, "reason", query)
        self.assertEqual(len(self.calls()), 1)


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.session = LocalSession(Mock())
        self.service = AttachmentService(self.session, Mock())
        self.file = {"sys_id": RECORD, "file_name": "test.txt"}
        self.context = FileContext(
            self.session._page, BASE, "sc_req_item", ITEM, [self.file], True, True, 1000
        )

    def test_upload_size_and_absolute_path_are_checked_before_http(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"NTU_ONESTOP_UPLOAD_DIR": directory}),
        ):
            f = Path(directory) / "example.txt"
            f.write_bytes(b"content")
            with self.assertRaisesRegex(OneStopError, "size limit"):
                upload_file(str(f), 2)
            with self.assertRaisesRegex(OneStopError, "absolute"):
                upload_file("relative.txt")
            self.assertEqual(upload_file(str(f))[2], b"content")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "Named pipes are not supported")
    def test_upload_named_pipe_is_refused_without_waiting_for_a_writer(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"NTU_ONESTOP_UPLOAD_DIR": directory}),
        ):
            path = Path(directory) / "pipe"
            os.mkfifo(path)
            with self.assertRaisesRegex(OneStopError, "not a regular file"):
                upload_file(str(path))

    def test_upload_requires_approved_directory_and_rejects_symlinks(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            tempfile.TemporaryDirectory() as outside,
        ):
            secret = Path(outside) / "secret.txt"
            secret.write_text("private")
            link = Path(directory) / "link.txt"
            link.symlink_to(secret)
            with (
                patch.dict(os.environ, {"NTU_ONESTOP_UPLOAD_DIR": ""}),
                self.assertRaisesRegex(OneStopError, "disabled"),
            ):
                upload_file(str(secret))
            with patch.dict(os.environ, {"NTU_ONESTOP_UPLOAD_DIR": directory}):
                with self.assertRaisesRegex(OneStopError, "approved"):
                    upload_file(str(secret))
                with self.assertRaises(OneStopError):
                    upload_file(str(link))

    def test_delete_requires_target_membership_and_edit_permission(self):
        with (
            patch.object(self.service, "context", return_value=self.context),
            patch(
                "all_abt_ntu.services.onestop.attachments.service.evaluate"
            ) as native,
        ):
            with self.assertRaisesRegex(OneStopError, "verified resource"):
                self.service.delete({}, COMMENT)
            native.assert_not_called()
            self.context.can_delete = False
            with self.assertRaises(OneStopError):
                self.service.delete({}, RECORD)
            native.assert_not_called()
            self.context.can_delete = True
            self.service.delete({}, RECORD)
            self.assertEqual(native.call_args.args[2], RECORD)

    def test_download_new_file_digest_and_no_overwrite_or_unlisted_id(self):
        response = Mock(
            status=200, headers={"content-type": "application/octet-stream"}
        )
        response.body.return_value = b"hello"
        self.session._context = SimpleNamespace(
            request=SimpleNamespace(get=Mock(return_value=response))
        )
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(self.service, "context", return_value=self.context),
        ):
            destination = str(Path(directory) / "new.txt")
            with self.assertRaisesRegex(OneStopError, "not listed"):
                self.service.download({}, COMMENT, destination)
            result = self.service.download({}, RECORD, destination)
            self.assertEqual(result.bytes_written, 5)
            self.assertEqual(
                result.sha256,
                "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
            )
            with self.assertRaisesRegex(OneStopError, "must be new"):
                self.service.download({}, RECORD, destination)
            self.assertEqual(Path(destination).read_bytes(), b"hello")
            self.assertEqual(self.session._context.request.get.call_count, 1)
