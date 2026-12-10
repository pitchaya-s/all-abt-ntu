# Student Intranet CLI reference

[Service overview](../index.md) · [MCP reference](../mcp/index.md)

Use `ntu intranet --help` for the command list and append `--help` for command options. The CLI reuses your saved Microsoft profile and prompts for Authenticator approval in the terminal when Microsoft requires it. Add `--json` to write the structured result to stdout.

Replace uppercase placeholders with values from an earlier command. A site is written as a path, such as `dept/sasd/oas`, or as its address.

<a id="cmd-intranet-search"></a>
## Search

```sh
ntu intranet search "leave of absence"
ntu intranet search "course registration" --kind document --file-type pdf --site dept/sasd/oas
ntu intranet search registration --modified-after 2026-11-01 --limit 25 --start 25
```

`--kind` is `page`, `document`, `event` or `site`. Pass the `next_start` of one result as `--start` for the next.

<a id="cmd-intranet-browse"></a>
## Browse

```sh
ntu intranet sites academic       # office and school sites, optionally filtered by words
ntu intranet filters              # site paths, file types and catalogue values
ntu intranet navigation           # the top and side menus
ntu intranet eservices "degree audit"
ntu intranet eservices --school CCDS --office OAS --limit 50 --offset 50
ntu intranet pages dept/sasd/oas --title-contains Leave
ntu intranet documents "dept/sasd/oas/Shared Documents"
```

`pages` lists newest changes first. When it prints a `next_cursor`, run the same command again with `--cursor`.

<a id="cmd-intranet-read"></a>
## Read

```sh
ntu intranet page PAGE_URL
ntu intranet read DOCUMENT_URL --max-pages 5
ntu intranet events --site dept/sasd/oas --start-date 2026-12-01 --end-date 2026-12-31
```

`read` handles PDF, Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`) and plain text. Events are in Singapore time.

<a id="cmd-intranet-download"></a>
## Download

```sh
ntu intranet download DOCUMENT_URL ./schedule.pdf
```

The destination must be a new file. The command asks for confirmation in an interactive terminal.
