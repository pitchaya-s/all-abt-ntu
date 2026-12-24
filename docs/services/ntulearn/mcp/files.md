# NTULearn: Attachments and downloads MCP tools

[Service overview](../index.md) · [CLI reference](../cli/index.md) · [All MCP tools](index.md) · [Data types](types.md)

## Attachments and downloads

Inputs are required only where marked. A required output field may still be `null` if its type allows it. See [data types](types.md) for nested objects.

### `ntulearn_get_content_attachments`

List direct attachments and files embedded in Blackboard Ultra Documents. For an Ultra Document, use the page ID or an individual content block ID. External and LTI links are excluded.

Pass the same `course_id` and `content_id` with the returned attachment ID to `ntulearn_read_file_content` or `ntulearn_download_file`.

**Returns:** attachment IDs, filenames, and MIME types when available.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `course_id` | `string` | Yes | Blackboard course ID or enrolled course code; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `content_id` | `string` | Yes | NTULearn ID returned by another tool; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `limit` | `integer` | No | minimum: `1`; maximum: `100`; default: `50` |
| `offset` | `integer` | No | minimum: `0`; default: `0` |
| `refresh` | `boolean` | No | default: `false` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `retrieved_at` | `string` | Yes | format: `date-time` |
| `from_cache` | `boolean` | Yes | — |
| `cache_age_seconds` | `integer` | Yes | — |
| `course_id` | `string` | Yes | — |
| `content_id` | `string` | Yes | — |
| `attachments` | array of [`Attachment`](types.md#mcp-type-attachment) | Yes | — |
| `offset` | `integer` | Yes | — |
| `next_offset` | `integer` or `null` | Yes | — |

### `ntulearn_read_file_content`

Read an attachment inline as text: PDF, DOCX, PPTX, XLSX and UTF text/code. Get attachment_id from ntulearn_get_content_attachments. Reports truncation; no OCR, image interpretation or external LTI downloads. Temporary files are removed.

**Inputs:** `course_id`, `content_id`, `attachment_id`; optional `max_chars` of 1–100000 with default 20000 and `max_pages` of 1–50 with default 20.

**Returns:** the filename, extracted `text`, `truncated`, retrieval time, and PDF page counts when applicable. Supports PDF, DOCX, PPTX including text notes, XLSX, and supported UTF-8/UTF-16 text/code files. PDFs are read from the beginning up to the page/character limit. Extraction is text-only: scanned images and diagrams are not interpreted, and OCR is not performed. Temporary files are removed after extraction.

Each Word or PowerPoint paragraph is one line. Spreadsheet rows are lines with tabs between columns, and an empty cell leaves its column blank. A cell with a formula shows the result saved in the file, or the formula itself when the file holds no result.

Unsupported, encrypted, malformed, or oversized documents produce an actionable error. Inline reading supports files up to 20 MB and has a 30-second extraction timeout. Use `ntulearn_download_file` to save larger files for local viewing.

```json
{"course_id":"_100_1","content_id":"_200_1","attachment_id":"_300_1","max_pages":5,"max_chars":10000}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `course_id` | `string` | Yes | Blackboard course ID or enrolled course code; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `content_id` | `string` | Yes | NTULearn ID returned by another tool; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `attachment_id` | `string` | Yes | NTULearn ID returned by another tool; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `max_chars` | `integer` | No | minimum: `1`; maximum: `100000`; default: `20000` |
| `max_pages` | `integer` | No | minimum: `1`; maximum: `50`; default: `20` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `course_id` | `string` | Yes | — |
| `content_id` | `string` | Yes | — |
| `attachment_id` | `string` | Yes | — |
| `file_name` | `string` | Yes | — |
| `text` | `string` | Yes | — |
| `truncated` | `boolean` | Yes | — |
| `pages_read` | `integer` or `null` | No | default: `null` |
| `total_pages` | `integer` or `null` | No | default: `null` |
| `retrieved_at` | `string` | Yes | format: `date-time` |

### `ntulearn_download_file`

Download a Blackboard attachment or a file embedded in an Ultra Document to a new local file. Set `max_bytes` to impose a size limit.

**Inputs:** `course_id`, `content_id`, `attachment_id`, and a `destination`: a file name or a path inside the [download directory](../../../mcp/configuration.md#local-files). Its parent directory must already exist.

**Returns:** saved path, bytes written, and download time. Downloads never overwrite an existing file. Supported redirects stay on NTU or Blackboard delivery hosts. University cookies stay on NTULearn.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `course_id` | `string` | Yes | Blackboard course ID or enrolled course code; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `content_id` | `string` | Yes | NTULearn ID returned by another tool; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `attachment_id` | `string` | Yes | NTULearn ID returned by another tool; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `destination` | `string` | Yes | — |
| `max_bytes` | `integer` or `null` | No | Minimum: `1`. Omit to download without a size limit. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `path` | `string` | Yes | — |
| `bytes_written` | `integer` | Yes | minimum: `0` |
| `downloaded_at` | `string` | Yes | format: `date-time` |

### `ntulearn_download_video`

Download a Kaltura video embedded in an NTULearn content item to a new local file. Uses your normal course access and a short-lived viewer session; max_mb is 1–2000, existing files are never overwritten, and NTULearn is not modified.

**Inputs:** `course_id`, `content_id`, a `destination` that is a file name or a path inside the [download directory](../../../mcp/configuration.md#local-files), and optional `max_mb` from 1–2000 (default 1000). The parent directory must already exist.

**Returns:** saved path, bytes written, and download time. Supports Kaltura players embedded in NTULearn content. It obtains the player’s short-lived viewer session in a temporary Chromium context, then streams the Kaltura download to disk. NTU cookies are used only for the NTULearn WebDAV wrapper and are never sent to Blackboard or Kaltura. Existing files and symbolic-link directories are rejected; failed partial downloads are removed. The item must be visible to your account and Kaltura must provide a downloadable source. This tool requires the optional `personal` dependencies and installed Chromium.

```json
{"course_id":"_100_1","content_id":"_200_1","destination":"/path/to/lecture.mp4","max_mb":1000}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `course_id` | `string` | Yes | Blackboard course ID or enrolled course code; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `content_id` | `string` | Yes | NTULearn ID returned by another tool; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `destination` | `string` | Yes | — |
| `max_mb` | `integer` | No | minimum: `1`; maximum: `2000`; default: `1000` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `path` | `string` | Yes | — |
| `bytes_written` | `integer` | Yes | minimum: `0` |
| `downloaded_at` | `string` | Yes | format: `date-time` |

### `ntulearn_download_course`

Recursively save readable Blackboard attachments under destination/course_id with content folder names and stable file IDs. Batch limits and inaccessible files are reported in issues.

**Inputs:** `course_id`, a `destination` directory inside the [download directory](../../../mcp/configuration.md#local-files); optional traversal limits and refresh; `max_files` of 1–500 with default 100, `max_total_mb` of 1–500 with default 200, and `max_requests` with default 200.

**Returns:** destination, file statuses of `downloaded`, `skipped_existing`, or `failed`, bytes written, and coverage/issues. Files are saved beneath `destination/course_id` using content-folder names and stable IDs. Downloads run as the tree is traversed. Existing regular files are skipped, symbolic-link directories are rejected, and files are never overwritten. Each download counts toward the total batch size limit.

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `course_id` | `string` | Yes | Blackboard course ID or enrolled course code; pattern: `^[A-Za-z0-9_-]{1,80}$` |
| `destination` | `string` | Yes | — |
| `max_depth` | `integer` | No | minimum: `1`; maximum: `10`; default: `5` |
| `max_nodes` | `integer` | No | minimum: `1`; maximum: `5000`; default: `1000` |
| `max_files` | `integer` | No | minimum: `1`; maximum: `500`; default: `100` |
| `max_total_mb` | `integer` | No | minimum: `1`; maximum: `500`; default: `200` |
| `max_requests` | `integer` | No | minimum: `1`; maximum: `200`; default: `200` |
| `refresh` | `boolean` | No | default: `false` |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `retrieved_at` | `string` | Yes | format: `date-time` |
| `from_cache` | `boolean` | Yes | — |
| `cache_age_seconds` | `integer` | Yes | — |
| `complete` | `boolean` | Yes | — |
| `requests_used` | `integer` | Yes | — |
| `issues` | array of [`Issue`](types.md#mcp-type-issue) | Yes | — |
| `course_id` | `string` | Yes | — |
| `destination` | `string` | Yes | — |
| `files` | array of [`CourseDownloadFile`](types.md#mcp-type-coursedownloadfile) | Yes | — |
| `bytes_written` | `integer` | Yes | — |

See the [MCP data types](types.md) for nested object fields.
