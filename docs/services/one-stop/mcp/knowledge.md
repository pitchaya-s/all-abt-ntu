# One Stop: Knowledge MCP tools

[Service overview](../index.md) · [CLI reference](../cli/index.md) · [All MCP tools](index.md) · [Data types](types.md)

## Knowledge

Search the knowledge base, then read an article by its ID. These tools only read.

### `onestop_search_knowledge`

Search the signed-in student's One Stop knowledge base. Returns article IDs, numbers, titles, snippets, published dates and portal links. Follows NTU search relevance; results need not contain the query in their title. Coverage is not guaranteed exhaustive; next_offset pages retrieved matches only.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `query` | `string` | Yes | minimum length: `1`; maximum length: `200` |
| `limit` | `integer` | No | minimum: `1`; maximum: `100`; default: `20` |
| `offset` | `integer` | No | minimum: `0`; default: `0` |
| `refresh` | `boolean` | No | default: `false` |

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
| `query` | `string` | Yes | — |
| `articles` | array of [`KnowledgeResult`](types.md#mcp-type-knowledgeresult) | Yes | — |

Unknown fields are not accepted.

### `onestop_get_knowledge_article`

Read a knowledge article's text, text-template sections or wiki body by article_id from search_knowledge, with text pagination and source links. The portal may resolve an older ID to its current version. Does not fetch linked files or images, rate, subscribe to, or comment on articles. Unsupported templates return an explicit error.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `article_id` | `string` | Yes | pattern: `^[0-9a-f]{32}$` |
| `offset` | `integer` | No | minimum: `0`; default: `0` |
| `max_chars` | `integer` | No | minimum: `1`; maximum: `50000`; default: `12000` |
| `refresh` | `boolean` | No | default: `false` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `retrieved_at` | `string` | Yes | format: `date-time` |
| `source_url` | `string` | Yes | — |
| `cached` | `boolean` | Yes | — |
| `article_id` | `string` | Yes | — |
| `number` | `string` | Yes | — |
| `title` | `string` | Yes | — |
| `updated_on` | `string` or `null` | Yes | — |
| `text` | `string` | Yes | — |
| `total_characters` | `integer` | Yes | — |
| `offset` | `integer` | Yes | — |
| `next_offset` | `integer` or `null` | Yes | — |
| `links` | array of [`Link`](types.md#mcp-type-link) | Yes | — |

Unknown fields are not accepted.

