# InPlace CLI reference

[Service overview](../index.md) · [MCP reference](../mcp/index.md)

Use `ntu inplace --help` for the command list and append `--help` for command options. The CLI reuses your saved Microsoft profile and prompts for Authenticator approval in the terminal when Microsoft requires it. Add `--json` to write the structured result to stdout. Times are Singapore time.

Replace uppercase placeholders with values from an earlier command.

<a id="cmd-inplace-overview"></a>
## Overview and requirements

```sh
ntu inplace overview         # to-do items, notifications and counts
ntu inplace requirements     # hours required and completed
ntu inplace placements --status upcoming
ntu inplace calendar --start-date 2027-01-01 --end-date 2027-03-31
```

<a id="cmd-inplace-opportunities"></a>
## Opportunities

```sh
ntu inplace filters                                   # types and tags with their ids
ntu inplace opportunities Jurong --applications open
ntu inplace opportunities --tag TAG_ID --tag TAG_ID --starts-after 2027-01-01 --limit 50
ntu inplace opportunity OPPORTUNITY_ID
ntu inplace shortlist OPPORTUNITY_ID            # add to your shortlist
ntu inplace shortlist OPPORTUNITY_ID --remove   # take it off
ntu inplace opportunities --shortlisted-only
```

`--applications` is `open`, `not_yet_open` or `closed`. When a listing prints a `next_offset`, pass it as `--offset`. Opening an opportunity makes InPlace show it as Viewed, as the portal does; listing does not. `shortlist` asks for confirmation; it does not apply.

<a id="cmd-inplace-documents"></a>
## Documents

```sh
ntu inplace documents
ntu inplace read FILE_ID --max-pages 5
ntu inplace download FILE_ID ./placement-letter.doc
```

A file id comes from `documents` or from an opportunity's attachments. `download` asks for confirmation and never replaces an existing file.
