# One Stop: Payments MCP tools

[Service overview](../index.md) · [CLI reference](../cli/index.md) · [All MCP tools](index.md) · [Data types](types.md)

## Payments

The payment directory lists services such as tuition, library fines and document fees. Payment tools prepare a link to the native gateway for the user to complete the payment.

### `onestop_list_payment_services`

Search/browse services in the student's native payment directory, preserving its active/category/access filter. Use leading * for substring search. Does not create a payment or charge anything.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `query` | `string` | No | maximum length: `100`; default: `""` |
| `limit` | `integer` | No | minimum: `1`; maximum: `100`; default: `20` |
| `offset` | `integer` | No | minimum: `0`; default: `0` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `offset` | `integer` | Yes | minimum: `0` |
| `available_count` | `integer` | Yes | minimum: `0` |
| `total_count` | `integer` or `null` | Yes | minimum: `0` |
| `complete` | `boolean` | Yes | — |
| `next_offset` | `integer` or `null` | Yes | minimum: `0` |
| `retrieved_at` | `string` | Yes | format: `date-time` |
| `source_url` | `string` | Yes | — |
| `cached` | `boolean` | Yes | — |
| `records` | array of [`PortalRecord`](types.md#mcp-type-portalrecord) | Yes | — |

Unknown fields are not accepted.

### `onestop_get_payment_service`

Read a visible payment service's native fixed-amount information. The ID must appear in your payment directory. Variable amounts are completed at the separate payment gateway.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `service_id` | `string` | Yes | pattern: `^[0-9a-f]{32}$` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `retrieved_at` | `string` | Yes | format: `date-time` |
| `source_url` | `string` | Yes | — |
| `cached` | `boolean` | Yes | — |
| `service_id` | `string` | Yes | — |
| `title` | `string` | Yes | — |
| `fixed_amount` | `string` or `null` | Yes | — |

Unknown fields are not accepted.

### `onestop_prepare_payment`

Ask One Stop to prepare a checkout link for a visible payment service. Returns the native HTTPS gateway URL for the user to open and complete. Does not enter bank/card credentials, authenticate with a bank, or confirm a charge.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `service_id` | `string` | Yes | pattern: `^[0-9a-f]{32}$` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `service_id` | `string` | Yes | — |
| `title` | `string` | Yes | — |
| `checkout_url` | `string` | Yes | — |
| `requires_browser_completion` | `true` | No | default: `true` |

Unknown fields are not accepted.

