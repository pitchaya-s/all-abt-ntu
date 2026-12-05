# Outlook people MCP tools

[Service overview](../index.md) · [All MCP tools](index.md) · [Data types](types.md) · [CLI reference](../cli/people.md)

| Tool | Inputs | Result |
| --- | --- | --- |
| [`outlook_list_contacts`](#outlook_list_contacts) | None | Visible personal contact names |
| [`outlook_create_contact`](#outlook_create_contact) | `contact` | New contact and save outcome |
| [`outlook_update_contact`](#outlook_update_contact) | `target`, `contact` | Updated contact and save outcome |
| [`outlook_delete_contact`](#outlook_delete_contact) | `target` | Selected contact and deletion outcome |

A `target` is the exact contact name from `outlook_list_contacts`. A `contact` has `first_name` and optional `last_name` and `email`. Omitted optional fields keep their current values during an update. Use an empty `last_name` or `null` `email` to clear the field.

Use the Outlook workspace for contact details, directory search, contact lists, and additional contact fields. [Workspace tools](workspace.md) · [Outlook People](https://support.microsoft.com/en-us/outlook/using-contacts-people-in-outlook-on-the-web)

## Tool details

### `outlook_list_contacts`

List the personal contact names exposed in the current Outlook People list. Use an exact visible name as `target` for updating or deleting a contact. Advanced fields and directory results are available through the People workspace.

**Example arguments**

```json
{}
```

**Inputs**

Pass an empty argument object.

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `contacts` | Array of `string` | Yes | Visible personal contact display names. |

[`ntu outlook people list`](../cli/people.md#cmd-outlook-people-list)

### `outlook_create_contact`

Create a personal contact from a given name and optionally a surname and email address. The result reports the saved display name and creation outcome. Check the contacts list if the result is `unconfirmed`.

The MCP host requests confirmation.

**Example arguments**

```json
{
  "contact": {
    "first_name": "Taylor",
    "last_name": "Example",
    "email": "taylor@example.invalid"
  }
}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `contact` | [`OutlookContact`](types.md#mcp-type-outlookcontact) | Yes | Supplied contact fields. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"completed"`, `"reopened"`, `"unconfirmed"` | Yes | Observed contact or task action outcome. |
| `name` | `string` | Yes | Contact display name or task title. |

[`ntu outlook people create`](../cli/people.md#cmd-outlook-people-create)

### `outlook_update_contact`

Update the personal contact with the exact current display name. Provide `contact.first_name` and any fields you want to change. Omitted optional fields keep their current values. Pass `""` for `last_name` or `null` for `email` to clear the supplied field.

The MCP host requests confirmation.

**Example arguments**

```json
{"target": "Taylor Example", "contact": {"first_name": "Taylor", "email": null}}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `target` | `string` | Yes | Exact current contact display name. 1 through 320 characters. |
| `contact` | [`OutlookContact`](types.md#mcp-type-outlookcontact) | Yes | Supplied contact fields. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"completed"`, `"reopened"`, `"unconfirmed"` | Yes | Observed contact or task action outcome. |
| `name` | `string` | Yes | Contact display name or task title. |

[`ntu outlook people update`](../cli/people.md#cmd-outlook-people-update)

### `outlook_delete_contact`

Delete the personal contact with the exact current display name. The name must identify one visible contact. Check the contacts list if the result is `unconfirmed`.

The MCP host requests confirmation.

**Example arguments**

```json
{"target": "Taylor Example"}
```

**Inputs**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `target` | `string` | Yes | Exact current contact display name. 1 through 320 characters. |

**Output**

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `outcome` | `"created"`, `"updated"`, `"deleted"`, `"completed"`, `"reopened"`, `"unconfirmed"` | Yes | Observed contact or task action outcome. |
| `name` | `string` | Yes | Contact display name or task title. |

[`ntu outlook people delete`](../cli/people.md#cmd-outlook-people-delete)
