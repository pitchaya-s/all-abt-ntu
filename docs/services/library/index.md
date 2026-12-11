# Library

[Service overview](index.md) · [CLI reference](cli/index.md) · [MCP reference](mcp/index.md)

Search OneSearch, inspect catalogue records and holdings, find past exam papers, or discover library facilities. Public access labels do not guarantee a subscription, a loanable copy or current seat availability.

## Past Year Exam Papers

Find papers and appendices by exact course code in the [NTU Library Exam Question Papers repository](https://entuedu.sharepoint.com/sites/lib-repository/exam-question-papers/Shared%20Documents/Forms/AllItems.aspx). The repository uses the shared Microsoft sign-in. In the CLI, run [`ntu auth microsoft login`](../../cli/auth.md#remember-microsoft-sign-in) and use `ntu library exam-papers`. In the personal MCP profile, sign in with `microsoft_auth_start` and search with `library_search_exam_papers`. [CLI commands](cli/index.md#cmd-library-exam-papers) · [MCP tools](mcp/index.md#library_search_exam_papers)

The library stores papers in undergraduate and graduate term folders. Search reads the SharePoint list directly and matches each course code in the filename, including cross-listed codes. The filename supplies the exam year and semester. Each result also includes the folder's term and a flag if the two disagree. Paper IDs identify individual files, including appendices and files that share a name. The repository's exclusion list is available in its root folder.

Use a match's paper ID to save its original PDF or extract text from an unprotected PDF with a text layer. Some papers are encrypted with copying disabled. Open those originals in a PDF viewer. PDF reads and downloads are capped at 50 MB. MCP downloads use the configured [download directory](../../mcp/configuration.md#local-files).

## Service notes


Catalogue discovery and library facility information in the shared `all-abt-ntu-mcp` server. Public tools need no credentials or API key. Detailed facility schedules use the [shared credential store](../../architecture/credentials.md#credential-storage), also used by STARS and NTULearn, and the optional Chromium installation. See the [getting started guide](../../getting-started.md) for installation and client configuration.

`mcp.py` defines public operations. `personal_tools.py` registers the authenticated facility schedule and exam paper operations in the local personal profile. `facilities/` contains the LibFacilities integration. `exam_papers.py` reads the exam paper library through the shared Microsoft SharePoint transport.

Results are typed and include `retrieved_at`, `source_url`, and `cached`. The shared public HTTP client caches responses for five minutes, bounds the cache to 64 entries, pools connections, permits up to two in-flight reads per client with 250 ms default pacing, applies a 20-second timeout, retries transient failures once, and limits each response to 8 MB. Public tools do not access account cookies, the keyring or a browser. Public HTTP settings are documented in the [shared runtime guide](../../architecture/public-http.md#public-http-reads).

### Sources

The deployment is linked from [NTU Library](https://www.ntu.edu.sg/education/libraries/); see also the [NTU OneSearch guide](https://libguides.ntu.edu.sg/OneSearch).

| Endpoint | Purpose |
| --- | --- |
| `https://ntu-sp.primo.exlibrisgroup.com/primaws/rest/pub/pnxs` | Catalogue search |
| `https://ntu-sp.primo.exlibrisgroup.com/primaws/rest/pub/pnxs/{context}/{record_id}` | Local or central-index record details |
| `https://ntu-sp.primo.exlibrisgroup.com/primaws/rest/pub/edelivery/{record_id}` | Published institutional full-text services and access notes |
| `https://libcalendar.ntu.edu.sg/` | Facility directory and notices |
| `https://libcalendar.ntu.edu.sg/map/{slug}` | Public floor-map configuration |
| `https://libcalendar.ntu.edu.sg/maps/search/spaces` | Public date/time map availability |
| `https://libcalendar.ntu.edu.sg/space/{id}` and `/spaces?lid=…&gid=…` | Authenticated facility descriptions and resource configuration |
| `https://libcalendar.ntu.edu.sg/spaces/availability/grid` | Read-only daily time-grid query |
| `https://entuedu.sharepoint.com/sites/lib-repository/exam-question-papers/_api/` | Authenticated library items and exam paper PDFs |

### Tests

Offline tests use synthetic catalogue, facility and exam paper responses. They check pagination, typed MCP results, facility status normalization, exact exam course-code matches, PDF text limits and private downloads.

```sh
uv run --extra personal python -m unittest discover -s tests/library -t . -v
```

Opt-in live stdio checks search pages, local and central record details, resource filtering, and ISBN search. Only statuses are printed:

```sh
uv run python -m tests.library.live_smoke
```

To also query a facility schedule using saved local credentials and Chromium:

```sh
uv run --extra personal python -m tests.library.live_smoke --personal
```

Live tests print statuses and counts only; they do not save credentials, bookings or account records.

### Limitation

These deployment-specific endpoints and HTML structures may change. OneSearch access covers catalogue discovery and published holdings. Catalogue and facility statuses are snapshots and may be incomplete or inconsistent. The facility schedule uses the site's own NTU sign-in flow and stops when it requests interactive verification.
