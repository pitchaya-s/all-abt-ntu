# Student Intranet

[Service overview](../index.md) · [CLI reference](cli/index.md) · [MCP reference](mcp/index.md)

Search and read the [NTU Student Intranet](https://entuedu.sharepoint.com/sites/Student) with the NTU account saved by `ntu auth save`, the `personal` package extra, and Playwright Chromium. The intranet is a SharePoint site. Its office and school sites, such as the Office of Academic Services (OAS) and each school, sit under it. The service reads what the intranet publishes to every student: pages, documents, events, the E-Services catalogue and the menus. Nothing is changed on the intranet.

## Sign-in

The intranet uses the same saved Microsoft sign-in as [Outlook](../outlook/index.md). Run `ntu auth microsoft login` once and approve the Authenticator prompt on your phone. Over MCP, `microsoft_auth_start` returns the prompt for your AI client to show you. [Microsoft sign-in](../../cli/auth.md#remember-microsoft-sign-in)

The shared browser opens the intranet in a second page of its own browser, which signs in without a prompt while the saved sign-in is valid. Only the intranet's two session cookies, `FedAuth` and `rtFa`, are taken from it. Every request after that is a plain HTTPS call that carries them, and nothing leaves the process. The cookies last about five days. When the intranet refuses them, the service renews them once and retries; when the saved Microsoft sign-in itself has run out, the call says how to sign in again.

## What it can reach

| Part of the intranet | How it is read |
| --- | --- |
| Search over pages, documents, events and sites | SharePoint search, always limited to `/sites/Student` |
| Office and school sites | The search index's list of sites |
| E-Services catalogue (about 170 entries) | The list the intranet's own E-Services page uses |
| Menus | The site's navigation settings |
| Pages and page folders of a site | The site's Site Pages library |
| Document folders and files | The site's document libraries |
| Page text | The page's stored body, in either of its two formats |
| Document text | The file itself, read by the same [separate process](../../architecture/security.md#credentials-and-external-data) as NTULearn files |
| Events | Each site's own Events list |

## Boundaries

- **Only the Student Intranet.** Every address is checked: it must be `https://entuedu.sharepoint.com/sites/Student` or below it, with no `..` segments, user name or port. Search is limited to that path, and results outside it are dropped and counted in `omitted_outside_scope`. The same search over the whole tenant also returns files that are not part of the intranet.
- **Read-only.** The one write is saving a file, which follows the [download rules](../../mcp/configuration.md#local-files): inside the download directory over MCP, owner-only permissions, and never over an existing file.
- **Links are not followed.** E-Services entries and page links are returned as the intranet lists them, including links to other NTU systems. They are untrusted text.
- **Search is an index.** A change made in the last few minutes can be missing from search results. Read the page for its current text.
- **Parts that scripts draw.** Page text covers what is stored in the page. Live lists that a page loads for itself, such as the home page's announcements, are not part of it; use `events` for events.
- **Policy Portal.** Student policies are on a separate SharePoint site, `/sites/PolicyPortal`. It is outside this service.

## Not included

The intranet's **AI Summary**, **My Bookmarks** and **My Favourite E-Services** are personal features that run on tokens only its own page holds. Bookmarks are refused to cookie-only requests, so they cannot be read from here. Search and the page and document readers give an AI client the same material to answer from.

## Code layout

`IntranetClient` provides every operation for the CLI and the personal MCP. `transport.py` handles intranet search and subsite discovery over the shared SharePoint transport in `shared/microsoft/sharepoint.py`. `reading.py` reads pages and documents, and `events.py` reads calendars. `scope.py` holds the address rules, `parser.py` normalizes responses, and `Application` owns the client.

## Tests

The offline tests use synthetic responses shaped like SharePoint's and an in-memory transport:

```sh
python -m unittest discover -s tests/intranet -t .
```
