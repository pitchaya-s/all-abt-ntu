# One Stop: Payments CLI commands

[One Stop overview](../index.md) · [All One Stop CLI topics](index.md) · [MCP reference](../mcp/index.md)

Find a payment service, check its amount, and get a checkout link. The link opens the native payment gateway; generating one does not complete payment.

```sh
ntu onestop payments services
```

Replace capitalized placeholders with values returned by the service. Use `--help` after a command for its current options. Choose a command to see its arguments, examples and result fields.

| Command | What it does |
| --- | --- |
| [`ntu onestop payments services`](commerce.md#cmd-onestop-payments-services) | Search/browse services in the student's native payment directory, preserving its active/category/access filter. |
| [`ntu onestop payments service`](commerce.md#cmd-onestop-payments-service) | Read a visible payment service's native fixed-amount information. |
| [`ntu onestop payments checkout-link`](commerce.md#cmd-onestop-payments-checkout-link) | Ask One Stop to prepare a checkout link for a visible payment service. |

## Command details

<a id="cmd-onestop-payments-services"></a>
### `ntu onestop payments services`

Search/browse services in the student's native payment directory, preserving its active/category/access filter.

#### Usage

```sh
ntu onestop payments services example
```

Use `ntu onestop payments services --help` for the current interface.

#### Arguments and options

- `QUERY`: The search terms. Quote multiword text so the shell passes it as one argument.
- `--limit`, `-l`: Maximum number of results to return in this page. Default: `20`.
- `--offset`: Number of results to skip before this page. Default: `0`.
- `--json`, `-j`: Write the result as JSON to stdout; diagnostics go to stderr.

#### Result

The result may include: `offset`, `available_count`, `total_count`, `complete`, `next_offset`, `retrieved_at`, `source_url`, `cached`, `records`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/commerce.md#onestop_list_payment_services).

<a id="cmd-onestop-payments-service"></a>
### `ntu onestop payments service`

Read a visible payment service's native fixed-amount information.

#### Usage

```sh
ntu onestop payments service SERVICE_ID
```

Replace the uppercase placeholders with values returned by the relevant listing or details command. Use `ntu onestop payments service --help` for the current interface.

#### Arguments and options

- `SERVICE_ID`: **Required.** The service ID returned by the relevant listing or details command.
- `--json`, `-j`: Write the result as JSON to stdout; diagnostics go to stderr.

#### Result

The result may include: `retrieved_at`, `source_url`, `cached`, `service_id`, `title`, `fixed_amount`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/commerce.md#onestop_get_payment_service).

<a id="cmd-onestop-payments-checkout-link"></a>
### `ntu onestop payments checkout-link`

Ask One Stop to prepare a checkout link for a visible payment service.

This operation requires local confirmation and is refused when confirmation cannot be obtained interactively.

#### Usage

```sh
ntu onestop payments checkout-link SERVICE_ID
```

Replace the uppercase placeholders with values returned by the relevant listing or details command. Use `ntu onestop payments checkout-link --help` for the current interface.

#### Arguments and options

- `SERVICE_ID`: **Required.** The service ID returned by the relevant listing or details command.
- `--json`, `-j`: Write the result as JSON to stdout; diagnostics go to stderr.

#### Result

The result may include: `service_id`, `title`, `checkout_url`, `requires_browser_completion`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/commerce.md#onestop_prepare_payment).
