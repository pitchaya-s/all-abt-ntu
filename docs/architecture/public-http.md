# Public HTTP reads

Faculty, news, campus services, OneSearch, MazeMap, and DR-NTU use `all_abt_ntu/public_http_client.py` for pooled public HTTPS reads. Each service keeps a five-minute response cache bounded to 64 entries and 16 MB, reuses connections, limits concurrent requests, and spaces request starts. The client follows HTTPS redirects to the service's allowed hosts, rejects cookies, and requests uncompressed responses to enforce the 8 MB body limit. It retries once at most for transient network errors, HTTP 429, or selected 5xx responses. A `Retry-After` outside the retry budget ends the lookup with an error.

The pool opens on the first upstream request. Campus service searches also reuse parsed pages when the response bytes match. The HTTP response cache determines freshness and handles refresh requests.

Set these variables before starting the server to tune the public-read scheduler:

| Variable | Default | Range | Effect |
| --- | --- | --- | --- |
| `NTU_PUBLIC_HTTP_CONCURRENCY` | `2` | 1–8 | Maximum in-flight requests per host across public service clients in this process |
| `NTU_PUBLIC_HTTP_INTERVAL_SECONDS` | `0.25` | 0–10 | Minimum spacing between request starts to the same host across public service clients in this process |
| `NTU_PUBLIC_HTTP_TIMEOUT_SECONDS` | `20` | 1–120 | Request timeout in seconds |
| `NTU_PUBLIC_HTTP_MAX_RETRY_DELAY_SECONDS` | `10` | 0–30 | Longest provider-requested wait the client will perform before retrying |

These limits are shared by all public clients in this process, grouped by host; hosted replicas keep independent limits. Omnibus and the public STARS pages keep their own clients, caches and retry counts, but they follow redirects and bound responses through the same code and share the per-host scheduler. Authenticated NTU endpoints are not merged into this public client.
