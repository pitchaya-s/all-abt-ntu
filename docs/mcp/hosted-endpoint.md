# Hosted endpoint

```
https://all-abt-ntu-mcp.vercel.app/mcp
```

The hosted server provides **public tools only**. You can connect without NTU credentials. Personal tools such as NTULearn and saving STARS plans require [local setup](index.md#local-setup).

## ChatGPT

Use ChatGPT on the web with a Business, Enterprise, or Edu workspace that allows you to add custom MCP servers. If you lack permission, ask a workspace owner or admin to connect the server. [ChatGPT workspace requirements](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt#availability-and-requirements)

1. Open [ChatGPT Plugins](https://chatgpt.com/plugins), open the **+** or **Add** menu, and select **Add custom MCP server**.
2. Name it `All About NTU`. Under **Connection**, paste the endpoint into **Server URL** and select **No authentication**.
3. Review the risk notice, select **I understand and want to continue**, and choose **Create as a plugin**. Review the tools ChatGPT discovers.
4. Install the plugin. In a new chat, type `@` and select **All About NTU**.

[OpenAI setup guide](https://developers.openai.com/api/docs/guides/custom-mcp-server)

[![ChatGPT Plugins page with Add custom MCP server highlighted in the Add menu](https://instawp.com/wp-content/uploads/2026/10/chatgpt-plugins-add-custom-mcp-server.webp){ loading="lazy" referrerpolicy="no-referrer" width="1200" }](https://instawp.com/wp-content/uploads/2026/10/chatgpt-plugins-add-custom-mcp-server.webp "Full-size screenshot from InstaWP")

## Claude

1. Open [Claude Connectors](https://claude.ai/customize/connectors) from **Customize**, then select **+ Add → Add custom connector**.
2. Name it `All About NTU`, paste the endpoint URL, and select **Continue**.
3. Review the detected settings and select **Continue**. Under **Authentication**, select **No sign in**, leave request headers empty, and select **Add**.
4. In a chat, open **+ → Connectors** and enable **All About NTU**.

For Team or Enterprise, an authorized person adds the connector under **Organization settings → Connectors → Add → Custom → Web**. Members can then find it under **Customize → Connectors** and select **Connect**. [Claude setup guide](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)

If your chat menu shows **Add connector**, you can also open **Add custom connector** there.

![Claude chat menu showing Add connector and Add custom connector](https://help.doit.com/assets/images/mcp-add-integration-0bcf901e4f7894241ac25de2096e67f5.png "Screenshot from DoiT"){ loading="lazy" referrerpolicy="no-referrer" width="640" }

## Other cloud AI clients

Use a client that supports custom remote MCP servers.

1. Open the MCP or connector settings and add a server with any name you like.
2. Paste the endpoint URL above.
3. Select **No authentication**. If the client asks for a transport, select **Streamable HTTP**.
4. Save and enable the server.

Use this server only if you trust the author of this repository.
