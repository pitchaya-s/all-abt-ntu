# One Stop: Appointments CLI commands

[One Stop overview](../index.md) · [All One Stop CLI topics](index.md) · [MCP reference](../mcp/index.md)

Book an appointment using a catalog item ID. Booking prepares the form, shows the booking rules for your chosen date and asks you to choose a slot before confirming. Upcoming appointments appear in `ntu onestop dashboard`. Cancellation and rescheduling are not available.

```sh
ntu onestop appointments book ITEM_ID
```

Replace capitalized placeholders with values returned by the service. Use `--help` after a command for its current options. Choose a command to see its arguments, examples and result fields.

| Command | What it does |
| --- | --- |
| [`ntu onestop appointments book`](appointments.md#cmd-onestop-appointments-book) | Prepare an appointment form, choose a slot and book it in one session. |

## Command details

<a id="cmd-onestop-appointments-book"></a>
### `ntu onestop appointments book`

Prepare an appointment form, choose a slot and book it in one session.

This interactive workflow keeps its temporary state in one process and asks for confirmation before submitting.

#### Usage

```sh
ntu onestop appointments book ITEM_ID
```

Replace the uppercase placeholders with values returned by the relevant listing or details command. Use `ntu onestop appointments book --help` for the current interface.

#### Arguments and options

- `ITEM_ID`: **Required.** The item ID returned by the relevant listing or details command.

#### Result

The result may include: `operation`, `completed_at`, `source_url`, `resource_id`, `outcome`, `verified`, `message`, `references`.

For the corresponding MCP operation and its field types, see the [MCP schema](../mcp/appointments.md#onestop_book_appointment).
