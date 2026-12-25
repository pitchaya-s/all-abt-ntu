# Hosting

Run All About NTU on your own machine or server. To connect to the existing All About NTU server, use the [hosted endpoint](hosted-endpoint.md).

## Stdio server

One installation with the `mcp` and `personal` extras supports both stdio profiles. Start `ntu mcp --profile public` for public tools or `ntu mcp --profile personal` to include authenticated tools. If no choices are saved on that machine, the tools of services added since the first releases, such as InPlace and Student Intranet, stay off until you run `ntu update --profile personal` there. For the personal profile, set up [NTU credentials](../getting-started.md#credentials) on the machine that runs it. That machine also holds any downloaded files.

### On the same computer

Install `ntu`, then use MCP setup with the **personal** profile to select tools and register a client.

```sh
uv tool install --python '>=3.10,<3.15' 'all-abt-ntu[cli,mcp,personal]@latest'
ntu mcp setup
```

For clients that accept a stdio command, configure this launcher directly.

```sh
ntu mcp --profile personal
```

To run without installing, use `uvx --python '>=3.10,<3.15' --from 'all-abt-ntu[cli,mcp,personal]@latest' ntu mcp setup` and the launcher `uvx --python '>=3.10,<3.15' --from 'all-abt-ntu[mcp,personal]@latest' ntu mcp --profile personal`.

### On another computer over SSH

Install `ntu` on the host. Run `ntu auth status` as the SSH user to check that the host's keyring is unlocked and readable from that login.

```sh
uv tool install --python '>=3.10,<3.15' 'all-abt-ntu[cli,mcp,personal]@latest'
ntu auth status
```

Configure your client to start the server through SSH. Replace `ntu-host` with your SSH host or alias and use the installed `ntu` path on that host. The SSH connection must work without prompts after you set up key authentication and verify the host key.

```sh
ssh -T -o BatchMode=yes ntu-host /home/ntu/.local/bin/ntu mcp --profile personal
```

For example, register the same command in Claude Code.

```sh
claude mcp add --transport stdio --scope user all-abt-ntu-private \
  -- ssh -T -o BatchMode=yes ntu-host /home/ntu/.local/bin/ntu mcp --profile personal
```

On Linux, a headless SSH login may need access to an existing unlocked keyring session. See [Linux keyring access](../architecture/credentials.md#linux-keyring-access) and [Claude Code's stdio setup](https://code.claude.com/docs/en/mcp#option-3-add-a-local-stdio-server).

### Cloud clients

- **ChatGPT** can use Secure MCP Tunnel. Configure `tunnel-client` on the host with the personal stdio command above. Keep it running and choose **Tunnel** when adding the server in ChatGPT Plugins. [OpenAI's Secure MCP Tunnel setup](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
- **Authenticated HTTPS** works with ChatGPT and Claude on the web. Run a gateway such as agentgateway that launches the personal stdio command and exposes it as Streamable HTTP. Require MCP OAuth, restrict access to your account, and verify that the gateway rejects requests without authentication. Add the gateway URL and choose **OAuth** in ChatGPT Plugins or **Sign in now** in Claude. The gateway must be reachable over HTTPS on port 443. [Agentgateway stdio](https://agentgateway.dev/docs/standalone/latest/integrations/mcp/servers/stdio/) · [Gateway authentication](https://agentgateway.dev/docs/standalone/latest/integrations/auth/) · [ChatGPT setup](https://developers.openai.com/api/docs/guides/custom-mcp-server) · [Claude custom connectors](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)

The built-in HTTP server serves public tools. Personal cloud connections must use the separate tunnel or authenticated gateway.

## Run the public HTTP server

Use the HTTP server when your client connects to a URL.

### Local setup

Clone the repository, install the server dependencies, and start the app.

```sh
git clone --branch main https://github.com/pitchaya-s/all-abt-ntu.git
cd all-abt-ntu
uv sync --locked --no-dev
uv run --no-sync uvicorn api.index:app --host 127.0.0.1 --port 8000
```

Add `http://127.0.0.1:8000/mcp` in an MCP client running on the same machine. Select **Streamable HTTP** and **No authentication**. The server provides public, read-only tools.

### HTTPS access

Expose the HTTP server through your deployment platform or an HTTPS reverse proxy. You can use a hostname assigned by your host or a domain you manage. Set `MCP_ALLOWED_HOSTS` to the bare hostnames clients use, separated by commas. If you use a reverse proxy, preserve the original `Host` header. Connect your client to the HTTPS URL ending in `/mcp` using **Streamable HTTP**.

Use `/health` to check the deployment. The `/mcp` endpoint accepts POST requests up to 1 MB and returns JSON using stateless Streamable HTTP. Each process limits some high-fan-out tools to 10 calls per minute per tool. Use your proxy or gateway to apply a limit across multiple instances.

### Vercel

The repository includes a Vercel configuration for the public server. If you use it, import the repository root with the **Other** framework preset and default install and build settings. The server detects Vercel's assigned hostnames automatically. Use the same `MCP_ALLOWED_HOSTS` setting for additional hostnames.
