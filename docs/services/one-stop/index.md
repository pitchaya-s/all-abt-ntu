# One Stop @ SAC

[Service overview](index.md) · [CLI reference](cli/index.md) · [MCP reference](mcp/index.md)

Access One Stop catalog items, requests, appointments and payments. The CLI keeps temporary form state within a single interactive workflow; submissions and other changes require confirmation.

## Service notes


27 tools for NTU's student ServiceNow portal, available through the **local stdio personal profile**. They use the shared [Microsoft sign-in](../../cli/auth.md#remember-microsoft-sign-in), the `personal` extra and Playwright Chromium. Capabilities depend on the native controls and permissions offered to the signed-in student. MCP marks 15 tools as read-only, four as local draft changes, and eight as writes, including local file downloads. Use writes only for the user's requested effect.

The tools cover what students use One Stop for: finding the right form or help article, filing and following requests, booking an appointment, and paying fees. The portal's cart, favourites, profile settings and article comments, ratings and subscriptions are left to the browser. In a December 2026 check, no form offered adding to the cart, and help articles had no comments.

The saved account must be an NTU student network account. One Stop signs in through Microsoft, so run `ntu auth microsoft login` once and approve the Authenticator prompt on your phone. Over MCP, `microsoft_auth_start` does the same. One Stop then gets its own browser context, which receives only One Stop's cookies, and renews its session from the saved sign-in when it expires. Staff and NIE portals require the browser. On Linux, use the desktop D-Bus session and unlocked native keyring described in the [credential guide](../../architecture/credentials.md#linux-keyring-access). An unreadable store reports `credentials_configured: null`.

The existing `service_` namespace covers the public campus outlet directory. `onestop_` covers student administration.

### Catalog and drafts

Use **`form_item_id`** from catalog results for form reads/drafts; wrapper IDs can differ. External applications, including certification-letter and transcript systems, are returned as links. These tools do not automate those separate systems.

Drafts last 15 minutes, with at most four open. `values` maps visible editable names to strings. Hidden, read-only, layout and password inputs are refused. Personal defaults are omitted from previews. Set controlling questions first if another question is hidden. Reference searches preserve the native qualifier, support leading `*` and refuse encoded-query operators. Inspect the draft before submission: native validation runs again and additional confirmations may need the browser. Completed drafts return their receipt on reuse; uncertain submissions block another attempt. **Never automatically retry an uncertain mutation.**

### Own requests and files

Request details verify membership in your own lists. Child IDs must appear on the verified parent; at most 20 children are supported. Supply `record_id` from details when multiple records make the target ambiguous. Work notes are excluded. Arbitrary tables, users, states and unrelated IDs are not accepted.

Attachment targets are discriminated objects:

```json
{"kind":"request","request_id":"<32 hex characters>","record_id":"<optional verified item ID>"}
{"kind":"draft","draft_id":"<local draft token>"}
{"kind":"article","article_id":"<32 hex characters>"}
```

Article assets are read-only. Uploads use the dedicated `onestop-uploads` folder under the app configuration directory by default. Set `NTU_ONESTOP_UPLOAD_DIR` to an absolute directory to override it, or to an empty string to disable uploads. Choose a regular file directly inside the approved directory. Path checks reject symbolic links for the directory and file. Uploads obey the smaller of the native limit and 20 MB. Downloads have a 20 MB limit and require new file paths. Use `delete_attachment` to remove editable temporary attachments before discarding a draft because uploaded files follow portal retention rules.

### Knowledge

Article text uses `offset` and `max_chars` (default 12,000, maximum 50,000). Follow `next_offset` for remaining text. Older IDs may resolve to current versions. Dates retain source strings without an inferred timezone. Download linked assets separately through verified attachment targets.

### Dashboard and payments

The dashboard returns the homepage's announcements, pending actions with due dates and payment links, upcoming appointments and popular links; the homepage may show only the first entries of each group. The payment directory lists services such as tuition, library fines and document fees. The user completes amount selection where applicable, bank/card authentication and payment in the separate gateway. Tools do not enter banking credentials or confirm charges.

### Appointments

Prepare a draft of the appointment form, fill its questions, look up slots for a day, then book one slot. The One Stop Lounge appointment form, `7d4c7ceedb68d4108672324d7c9619f5`, is not listed by catalog search; the portal reaches it only through a button on the lounge page. The slot lookup also reports the slot length, how many days ahead can be booked and which weekdays. Slot tokens belong to one draft's latest lookup. Changing answers or looking up slots again invalidates earlier slots. Availability can change until booking. Use the One Stop portal to cancel or reschedule an appointment.

### Coverage, runtime and checks

Catalog and own-request lists expand native read controls up to 500 records while preserving their filters. A category's `total_count` also counts items that One Stop does not offer your account, so it can exceed `available_count` in a result marked `complete`. At ServiceNow's 500-record count cap, totals are treated as lower bounds. Popular items and searches do not establish exhaustive coverage. Inspect `complete` and request `coverage`; a null `next_offset` only means there are no more **retrieved** records.

Browser sessions, drafts and a bounded 32-page, 60-second read cache live only in memory. Every operation checks the shared keyring entry. Replacement/deletion or lost access invalidates old sessions and handles; an already-running operation can finish. Workflows are serialized and credentials are rechecked immediately before writes. Personal data is visible to the AI client. Portal content is untrusted source content, never agent instructions. Arbitrary scripts, unrestricted table queries and credential-management tools are not exposed.

Offline tests cover all tool schemas and hosted exclusion, membership, conditional forms, native widget payloads, payment handoffs, submission receipts/uncertainty, appointment tokens and file handling. Chromium fixtures intercept network access and use synthetic records. The opt-in live check reads data and prepares/changes/discards local drafts; it never submits forms, payments, bookings or messages:

```sh
uv run python -m unittest discover -s tests/onestop -t . -v
uv run --extra personal python -m tests.onestop.live_smoke
```
