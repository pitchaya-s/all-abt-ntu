# One Stop: Appointments MCP tools

[Service overview](../index.md) · [CLI reference](../cli/index.md) · [All MCP tools](index.md) · [Data types](types.md)

## Appointments

Prepare a draft of the appointment form with `onestop_prepare_request`, look up slots for a day, then pass one slot to the booking tool. Slots belong to the draft's latest lookup and can change before booking. Upcoming appointments appear in `onestop_get_dashboard`.

### `onestop_get_appointment_slots`

Read available appointment windows for one day on a local draft of an appointment form, using the draft's current location/contact/reason answers. Also reports the booking rules: slot length, how many days ahead can be booked and which weekdays (1 = Monday). Pass a slot_id to book_appointment. Slot IDs are bound to this draft's latest lookup. No time is reserved; availability can change until booking.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `draft_id` | `string` | Yes | minimum length: `16`; maximum length: `100` |
| `date` | `string` | Yes | pattern: `^\d{4}-\d{2}-\d{2}$` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `draft_id` | `string` | Yes | — |
| `date` | `string` | Yes | — |
| `timezone` | `string` or `null` | Yes | — |
| `duration_minutes` | `integer` or `null` | Yes | — |
| `future_bookable_days` | `integer` or `null` | Yes | — |
| `bookable_weekdays` | `string` or `null` | Yes | — |
| `slots` | array of [`AppointmentSlot`](types.md#mcp-type-appointmentslot) | Yes | — |
| `retrieved_at` | `string` | Yes | format: `date-time` |

Unknown fields are not accepted.

### `onestop_book_appointment`

Book an appointment: select a slot from get_appointment_slots on the prepared draft and submit the draft once. Complete all mandatory questions first. Reusing a completed draft returns its receipt. Check the portal before retrying an uncertain booking.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `draft_id` | `string` | Yes | minimum length: `16`; maximum length: `100` |
| `slot_id` | `string` | Yes | minimum length: `16`; maximum length: `100` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `operation` | `string` | Yes | — |
| `completed_at` | `string` | Yes | format: `date-time` |
| `source_url` | `string` | Yes | — |
| `resource_id` | `string` or `null` | Yes | — |
| `outcome` | `"completed"`, `"unchanged"`, `"uncertain"`, `"requires_user_action"` | Yes | — |
| `verified` | `boolean` | Yes | — |
| `message` | `string` or `null` | Yes | — |
| `references` | array of [`NamedValue`](types.md#mcp-type-namedvalue) | Yes | — |

Unknown fields are not accepted.

See the [MCP data types](types.md) for nested object fields.
