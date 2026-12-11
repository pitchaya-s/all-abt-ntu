# One Stop: Dashboard MCP tool

[Service overview](../index.md) · [CLI reference](../cli/index.md) · [All MCP tools](index.md) · [Data types](types.md)

## Dashboard

The dashboard collects your announcements, pending actions such as bills with due dates and payment links, upcoming appointments, and popular links.

### `onestop_get_dashboard`

Read your One Stop homepage: announcements, pending actions with due dates and payment links, upcoming appointments and popular links. The homepage may show only the first entries of each group.

**Inputs**

None.

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `retrieved_at` | `string` | Yes | format: `date-time` |
| `source_url` | `string` | Yes | — |
| `cached` | `boolean` | Yes | — |
| `announcements` | array of [`PortalRecord`](types.md#mcp-type-portalrecord) | Yes | — |
| `actions` | array of [`PortalRecord`](types.md#mcp-type-portalrecord) | Yes | — |
| `appointments` | array of [`PortalRecord`](types.md#mcp-type-portalrecord) | Yes | — |
| `popular_links` | array of [`PortalRecord`](types.md#mcp-type-portalrecord) | Yes | — |

Unknown fields are not accepted.

