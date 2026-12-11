"""Register One Stop workflow operations and their action policies."""

from all_abt_ntu.mcp_adapters.tools import ToolPolicy


def register(
    registrar,
    name,
    function,
    *,
    effect="read",
    idempotent=False,
    destructive=False,
):
    registrar.tool(
        name="onestop_" + name,
        annotations=ToolPolicy(
            read_only_hint=effect == "read",
            idempotent_hint=effect == "read" or idempotent,
            destructive_hint=destructive,
            open_world_hint=True,
            failure_message="One Stop returned an unexpected workflow format or invalid input; no successful action was inferred.",
            uncertain_message="The action result could not be verified. It may have completed; check the portal before repeating it."
            if effect == "write"
            else None,
        ),
    )(function)


def register_tools(registrar, *, workflows=True):
    register(registrar, "get_dashboard", registrar.app.onestop_portal.dashboard)
    register(
        registrar,
        "list_payment_services",
        registrar.app.onestop_portal.list_payment_services,
    )
    register(
        registrar,
        "get_payment_service",
        registrar.app.onestop_portal.get_payment_service,
    )
    register(registrar, "get_request_activity", registrar.app.onestop_tickets.activity)
    register(registrar, "list_attachments", registrar.app.onestop_files.list)
    if workflows:
        register(registrar, "get_request_draft", registrar.app.onestop_forms.get)
        register(
            registrar,
            "search_form_references",
            registrar.app.onestop_forms.search_references,
        )
        register(
            registrar,
            "get_appointment_slots",
            registrar.app.onestop_appointments.slots,
            effect="local",
        )
        register(
            registrar,
            "prepare_request",
            registrar.app.onestop_forms.prepare,
            effect="local",
        )
        register(
            registrar,
            "update_request_draft",
            registrar.app.onestop_forms.update,
            effect="local",
        )
        register(
            registrar,
            "discard_request_draft",
            registrar.app.onestop_forms.discard,
            effect="local",
        )
        register(
            registrar,
            "submit_request",
            registrar.app.onestop_forms.submit,
            effect="write",
        )
        register(
            registrar,
            "prepare_payment",
            registrar.app.onestop_portal.prepare_payment,
            effect="write",
        )
        register(
            registrar,
            "reply_to_request",
            registrar.app.onestop_tickets.reply,
            effect="write",
        )
        register(
            registrar,
            "take_request_action",
            registrar.app.onestop_tickets.take_action,
            effect="write",
            destructive=True,
        )
        register(
            registrar,
            "upload_attachment",
            registrar.app.onestop_files.upload,
            effect="write",
        )
        register(
            registrar,
            "download_attachment",
            registrar.app.onestop_files.download,
            effect="write",
        )
        register(
            registrar,
            "delete_attachment",
            registrar.app.onestop_files.delete,
            effect="write",
            idempotent=True,
            destructive=True,
        )
        register(
            registrar,
            "book_appointment",
            registrar.app.onestop_appointments.book,
            effect="write",
        )
