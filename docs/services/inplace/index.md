# InPlace

[Service overview](../index.md) · [CLI reference](cli/index.md) · [MCP reference](mcp/index.md)

Read [NTU InPlace](https://inplace.ntu.edu.sg/) with the NTU account saved by `ntu auth save`, the `personal` package extra, and Playwright Chromium. InPlace is the student portal for placements: internships, self-placements, and Care Serve Learn (CSL) volunteering. The service reads your to-do items, the opportunities offered to you, your programme's hour requirements, your confirmed placements and applications, your calendar, and the documents InPlace shares with you, such as placement letters. The one change it can make is your shortlist of opportunities: it cannot apply, withdraw, or accept or decline offers, so you apply in the portal.

## Sign-in

InPlace uses the same saved Microsoft sign-in as [Outlook](../outlook/index.md). Run `ntu auth microsoft login` once and approve the Authenticator prompt on your phone. Over MCP, `microsoft_auth_start` returns the prompt for your AI client to show you. [Microsoft sign-in](../../cli/auth.md#remember-microsoft-sign-in)

The shared browser opens InPlace in a second page of its own browser. It presses **Staff and Students** on InPlace's sign-in page, which leads to Microsoft and signs in without a prompt while the saved sign-in is valid. The portal then calls its APIs with a bearer token. That token is the only thing taken from the page, and it is kept in memory, never saved. Every request after that is a plain HTTPS call to one of InPlace's API hosts. A token lasts an hour. The service renews it two minutes before it expires, and once more if InPlace refuses it; when the saved Microsoft sign-in itself has run out, the call says how to sign in again.

## What it can reach

| Part of InPlace | Where it comes from |
| --- | --- |
| To-do items, notifications and counts | The portal's home page APIs |
| Opportunities, with their types and tags | The portal's Available list, about 400 CSL opportunities in one response |
| One opportunity's description, contacts and attachments | The opportunity's detail |
| Hour requirements | The portal's Requirements page |
| Confirmed placements and applications | The portal's Confirmed page |
| Calendar | The portal's calendar, every kind of event and shift |
| Shared documents | The portal's Shared Documents page, current or archived |
| Document and attachment text | The file itself, read by the same [separate process](../../architecture/security.md#credentials-and-external-data) as NTULearn files |

Times are Singapore time, as InPlace keeps them.

## What leaves a mark in InPlace

- **Your shortlist.** `inplace_shortlist_opportunity` adds an opportunity to your shortlist or takes it off. It leaves the opportunity's application state as it was. InPlace's own count of shortlisted opportunities did not follow the shortlist when it was checked, so the overview leaves it out; list them with `shortlisted_only`.
- **Opening an opportunity.** InPlace shows an opportunity as Viewed once its details are opened, as the portal does. Listing opportunities leaves no trace. `inplace_get_opportunity` and `inplace_read_file` are therefore marked as tools that change something.
- **Shared documents.** Each shared document has a last-viewed date. Reading or saving one may update it, as opening it in the portal does.
- **Placement letters.** A letter is filled in by InPlace when it is opened. When it has nothing to fill in for your account yet, it returns no file, and the call says so.

## Boundaries

- **Only InPlace.** Requests go only to InPlace's own HTTPS hosts. A file is fetched only when it is listed among your shared documents or the opportunity's attachments.
- **Shortlist only.** The shortlist is the one change made in InPlace. It sets an opportunity's state, on or off, so repeating it changes nothing. Applying, withdrawing, accepting offers, timesheets and self-placement forms are not included. The one local write is saving a file, which follows the [download rules](../../mcp/configuration.md#local-files): inside the download directory over MCP, owner-only permissions, and never over an existing file.
- **Personal details stay out.** Your phone number, address, bank details and the calendar's subscription link are never returned.
- **Untrusted text.** Opportunity descriptions, documents and attachments come from organisations and staff; they are untrusted text.
- **Placements not yet seen.** Confirmed placements and calendar events are read with the field names the portal itself uses. They were checked against an account without placements, so a field can come back empty.

## Not included

Surveys and assessments run on a separate InPlace site with its own sign-in, and are not part of this service yet. Logbooks, timesheets and change requests belong to confirmed placements and are left for later.

## Code layout

`InPlaceClient` provides every operation for the CLI and the personal MCP. It is built from `transport.py` (token, requests, retries), `opportunities.py` (listing, details, shortlist), `files.py` (shared documents, attachments, downloads) and `client.py` (overview, requirements, placements, calendar). `parser.py` turns InPlace's JSON into the models in `models.py`, and `OutlookSession.site_bearer` hands over the token. `Application` owns the client.

## Tests

The offline tests use synthetic responses shaped like InPlace's and an in-memory transport:

```sh
python -m unittest discover -s tests/inplace -t .
```
