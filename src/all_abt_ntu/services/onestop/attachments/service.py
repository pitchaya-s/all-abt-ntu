"""Portal attachment context and verified attachment operations."""

from ..models import ActionResult, ID

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import os
from urllib.parse import urlencode

from pydantic import TypeAdapter

from all_abt_ntu.shared.local_files import download_path

from ..browser import action_result, commit, evaluate
from ..services.forms import draft_for
from ..models import (
    Attachment,
    Attachments,
    AttachmentTarget,
    FileDownload,
    OneStopError,
)
from ..parser import sys_id
from ..session import BASE
from .local_files import MAX_BYTES, upload_file


@dataclass
class FileContext:
    page: object
    source_url: str
    table: str
    record_id: str
    files: list
    can_upload: bool
    can_delete: bool
    max_bytes: int


def native_files(page, table, record_id):
    return evaluate(
        page,
        r"""
      const h=angular.element(document.body).injector().get('snAttachmentHandler').create(args.table,args.id);
      const files=await h.getAttachments();
      return files.map(f=>pick(f,['sys_id','file_name','size_bytes','size','content_type','state']));
    """,
        {"table": table, "id": record_id},
        asynchronous=True,
    )


def attachment(file, can_delete):
    attachment_id = sys_id(file["sys_id"])
    size = file.get("size_bytes")
    if isinstance(size, str) and size.isdigit():
        size = int(size)
    if type(size) is not int:
        size = None
    return Attachment(
        attachment_id=attachment_id,
        file_name=str(file["file_name"]),
        size_bytes=size,
        size_label=str(file["size"]) if file.get("size") is not None else None,
        content_type=file.get("content_type"),
        url=BASE + "/sys_attachment.do?" + urlencode({"sys_id": attachment_id}),
        can_delete=can_delete,
    )


def open_article(session, article_id):
    page = session.read(
        "kb_article_view", {"sys_kb_id": sys_id(article_id)}, refresh=True
    )
    data = page.data.get("article", {})
    if data.get("isValid") is not True or data.get("knowledgeExists") is not True:
        raise OneStopError(
            "This knowledge article is unavailable to the signed-in student."
        )
    return page, sys_id(data["article_sys_id"])


class AttachmentService:
    def __init__(self, session, tickets):
        self.session, self.tickets = session, tickets

    def context(self, session, revision, target):
        target = TypeAdapter(AttachmentTarget).validate_python(target)
        if target.kind == "request":
            ticket = self.tickets.context(
                session, revision, target.request_id, target.record_id
            )
            p = ticket.permissions
            if (
                p["attachment_record_id"] != ticket.record_id
                or p["attachment_table"] != ticket.table
            ):
                raise OneStopError(
                    "The portal did not verify this request's attachment container."
                )
            maximum = min(
                MAX_BYTES, int(float(p["max_attachment_mb"] or 20) * 1024 * 1024)
            )
            return FileContext(
                session._page,
                ticket.snapshot.source_url,
                ticket.table,
                ticket.record_id,
                native_files(session._page, ticket.table, ticket.record_id),
                p["can_upload"],
                p["can_delete"],
                maximum,
            )
        if target.kind == "draft":
            draft = draft_for(session, revision, target.draft_id)
            data = evaluate(
                draft.page,
                r"""
              const s=scope('ntu-widget-sc-cat-item-v2');
              return {table:s.data._attachmentTable,id:s.data._generatedItemGUID,
                allowed:s.c.showAttachments(),max_mb:s.data.maxAttachmentSize};
            """,
            )
            table, owner = data["table"], sys_id(data["id"])
            return FileContext(
                draft.page,
                draft.preview.source_url,
                table,
                owner,
                native_files(draft.page, table, owner),
                data["allowed"],
                data["allowed"],
                min(MAX_BYTES, int(float(data["max_mb"] or 20) * 1024 * 1024)),
            )
        page, article_id = open_article(session, target.article_id)
        files = evaluate(
            session._page,
            "return (scope('kb-article-content').data.attachments||[]).map(f=>pick(f,['sys_id','file_name','size_bytes','size','content_type','state']));",
        )
        return FileContext(
            session._page,
            page.source_url,
            "kb_knowledge",
            article_id,
            files,
            False,
            False,
            MAX_BYTES,
        )

    def list(self, target: AttachmentTarget) -> Attachments:
        "List attachments on a verified own request/item, a readable knowledge article, or an active local draft. Returns IDs, names, sizes, URLs and upload/delete permissions. Article assets are read-only."
        return self.session.workflow(self._list, target)

    def _list(self, session, revision, target):
        context = self.context(session, revision, target)
        return Attachments(
            retrieved_at=datetime.now(timezone.utc),
            source_url=context.source_url,
            cached=False,
            attachments=[attachment(f, context.can_delete) for f in context.files],
            can_upload=context.can_upload,
            max_upload_bytes=context.max_bytes,
        )

    def upload(self, target: AttachmentTarget, file_path: str) -> ActionResult:
        "Upload an explicitly selected file from the configured One Stop upload directory to the verified target. The default is the dedicated onestop-uploads folder in the app configuration directory; NTU_ONESTOP_UPLOAD_DIR can override it. Requires an absolute path and obeys the smaller of the source limit and 20 MB. Never chooses files automatically."
        return self.session.workflow(self._upload, target, file_path)

    def _upload(self, session, revision, target, path):
        context = self.context(session, revision, target)
        if not context.can_upload:
            raise OneStopError(
                "The native portal does not allow uploading to this resource in its current state."
            )
        name, mime, data = upload_file(path, context.max_bytes)

        def perform():
            token = context.page.evaluate("window.g_ck")
            response = session._context.request.post(
                BASE + "/angular.do",
                params={
                    "sysparm_type": "ngk_attachments",
                    "sys_id": context.record_id,
                    "table": context.table,
                    "action": "add",
                },
                multipart={
                    "attachments_modified": "true",
                    "sysparm_table": context.table,
                    "sysparm_sys_id": context.record_id,
                    "sysparm_nostack": "yes",
                    "sysparm_encryption_context": "",
                    "sysparm_ck": token,
                    "attachFile": {"name": name, "mimeType": mime, "buffer": data},
                },
                max_redirects=0,
                timeout=60000,
            )
            try:
                if response.status not in {200, 201} or len(response.body()) > 1000000:
                    raise OneStopError(
                        "The file upload did not return a verifiable receipt; inspect attachments before retrying."
                    )
                payload = response.json()
                file = payload.get("result", payload)
                file_id = sys_id(file["sys_id"])
            finally:
                response.dispose()
            evaluate(
                context.page,
                "const s=scopes.find(s=>s.attachmentHandler&&s.data&&(s.data._generatedItemGUID===args||s.data.sys_id===args)); if(s)s.attachmentHandler.getAttachmentList('added'); return true;",
                context.record_id,
            )
            context.page.wait_for_load_state("networkidle", timeout=15000)
            return file_id

        file_id = commit(session, revision, perform)
        return action_result(
            "upload_attachment",
            context.source_url,
            file_id,
            verified=True,
            outcome="completed",
        )

    def download(
        self, target: AttachmentTarget, attachment_id: ID, destination: str
    ) -> FileDownload:
        "Download a listed attachment of the verified target to a new file, up to 20 MB. Existing files and symbolic-link destinations are refused. Returns file size and SHA-256; does not execute or automatically open files."
        return self.session.workflow(
            self._download, target, sys_id(attachment_id), destination
        )

    def _download(self, session, revision, target, attachment_id, destination):
        context = self.context(session, revision, target)
        file = next((f for f in context.files if f["sys_id"] == attachment_id), None)
        if not file:
            raise OneStopError(
                "This attachment is not listed on the verified resource."
            )
        path = download_path(destination)
        if path.exists() or path.is_symlink() or not path.parent.is_dir():
            raise OneStopError("The destination must be new, in an existing directory.")
        response = session._context.request.get(
            BASE + "/sys_attachment.do",
            params={"sys_id": attachment_id},
            max_redirects=0,
            timeout=60000,
        )
        try:
            if response.status != 200 or (
                "text/html" in response.headers.get("content-type", "")
                and "attachment" not in response.headers.get("content-disposition", "")
            ):
                raise OneStopError(
                    "The portal did not return the authorized attachment file."
                )
            body = response.body()
            if len(body) > MAX_BYTES:
                raise OneStopError("The attachment exceeds the 20 MB download limit.")
        finally:
            response.dispose()
        try:
            fd = os.open(
                path,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            try:
                with os.fdopen(fd, "wb") as out:
                    out.write(body)
            except Exception:
                path.unlink(missing_ok=True)
                raise
        except OSError:
            raise OneStopError(
                "The new download file could not be written; existing files are never overwritten."
            ) from None
        return FileDownload(
            attachment_id=attachment_id,
            path=str(path),
            bytes_written=len(body),
            sha256=hashlib.sha256(body).hexdigest(),
            downloaded_at=datetime.now(timezone.utc),
        )

    def delete(self, target: AttachmentTarget, attachment_id: ID) -> ActionResult:
        "Delete an attachment only when it is listed on the verified target and native editing is allowed. Knowledge article assets and closed/read-only ticket attachments cannot be deleted."
        return self.session.workflow(self._delete, target, sys_id(attachment_id))

    def _delete(self, session, revision, target, attachment_id):
        context = self.context(session, revision, target)
        if not context.can_delete or not any(
            f["sys_id"] == attachment_id for f in context.files
        ):
            raise OneStopError(
                "This attachment is not deletable on the verified resource."
            )
        commit(
            session,
            revision,
            lambda: evaluate(
                context.page,
                "await angular.element(document.body).injector().get('snAttachmentHandler').deleteAttachment(args);return true;",
                attachment_id,
                asynchronous=True,
            ),
        )
        return action_result(
            "delete_attachment",
            context.source_url,
            attachment_id,
            outcome="uncertain",
            verified=False,
            message="The native deletion returned; refresh the attachment list to verify removal.",
        )
