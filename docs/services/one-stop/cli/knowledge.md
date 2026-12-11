# One Stop: Knowledge CLI commands

[One Stop overview](../index.md) · [All One Stop CLI topics](index.md) · [MCP reference](../mcp/index.md)

Search the knowledge base and read articles.

```sh
ntu onestop knowledge search "transcript" --limit 10
```

Replace capitalized placeholders with values returned by the service. Use `--help` after a command for its current options. Choose a command to see its arguments, examples and result fields.

| Command | What it does |
| --- | --- |
| [`ntu onestop knowledge search`](knowledge.md#cmd-onestop-knowledge-search) | Search the signed-in student's One Stop knowledge base. |
| [`ntu onestop knowledge article`](knowledge.md#cmd-onestop-knowledge-article) | Read a knowledge article's text, text-template sections or wiki body by article_id from search_knowledge, with text pagination and source links. |

## Command details

<a id="cmd-onestop-knowledge-search"></a>
### `ntu onestop knowledge search`

Search the signed-in student's One Stop knowledge base.

#### Usage

```sh
ntu onestop knowledge search example
```

Use `ntu onestop knowledge search --help` for the current interface.

#### Arguments and options

- `QUERY`: **Required.** The search terms. Quote multiword text so the shell passes it as one argument.
- `--limit`, `-l`: Maximum number of results to return in this page. Default: `20`.
- `--offset`: Number of results to skip before this page. Default: `0`.
- `--refresh`, `-r`: Fetch fresh data instead of using an available cached result.
- `--json`, `-j`: Write the result as JSON to stdout; diagnostics go to stderr.

#### Result

The result may include: `offset`, `available_count`, `total_count`, `complete`, `next_offset`, `retrieved_at`, `source_url`, `cached`, `query`, `articles`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/knowledge.md#onestop_search_knowledge).

<a id="cmd-onestop-knowledge-article"></a>
### `ntu onestop knowledge article`

Read a knowledge article's text, text-template sections or wiki body by article_id from search_knowledge, with text pagination and source links.

#### Usage

```sh
ntu onestop knowledge article ARTICLE_ID
```

Replace the uppercase placeholders with values returned by the relevant listing or details command. Use `ntu onestop knowledge article --help` for the current interface.

#### Arguments and options

- `ARTICLE_ID`: **Required.** The article ID returned by the relevant listing or details command.
- `--offset`: Number of results to skip before this page. Default: `0`.
- `--max-chars`: Maximum number of text characters to return. Default: `12000`.
- `--refresh`, `-r`: Fetch fresh data instead of using an available cached result.
- `--json`, `-j`: Write the result as JSON to stdout; diagnostics go to stderr.

#### Result

The result may include: `retrieved_at`, `source_url`, `cached`, `article_id`, `number`, `title`, `updated_on`, `text`, `total_characters`, `offset`, `next_offset`, `links`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/knowledge.md#onestop_get_knowledge_article).
