---
name: setup
description: >
  Connect to the Plex Search MCP server. In Claude Code, walks through server URL,
  authentication method (OAuth, or an API key as a fallback), and writes the mcpServers config entry.
  In claude.ai or Cowork, walks through adding Plex as a custom connector.
  Use when user says "set up plex", "connect to plex", "configure plex mcp", or
  needs to add/change their Plex MCP connection.
---

# Plex Search MCP Setup

Connect Claude to the Plex Search platform. The steps depend on where Claude runs:

- **Claude Code** (CLI, IDE, desktop Code tab): write an `mcpServers` entry. See "Gather
  Information" and the sections after it.
- **claude.ai or Cowork**: there is no local config file to write. Add Plex as a custom
  connector instead. See "claude.ai and Cowork" below.

If you are not sure which one the user is in, ask.

## claude.ai and Cowork

Tell the user to add Plex as a custom connector. Do not try to write a config file.

1. Open **Settings → Connectors** and select **Add custom connector**.
   On a Team or Enterprise plan, an Owner adds the connector for the organization first.
   Members then connect to it from their own Connectors settings.
2. Name: `Plex`. URL: `https://plexsearch.com/mcp`, or `https://<cell>.plexsearch.com/mcp`
   if their organization has its own cell (see "Cell-Specific Examples").
3. Select **Add**, then **Connect**, and sign in to Plex when the browser asks.
   Custom connectors use OAuth. An `x-api-key` header is not supported here.
4. In a chat, turn on the Plex connector in the tools menu, then verify as described in
   "Verify Connection".

## Claude Code

## Gather Information

Ask the user for:

1. **Cell name** (optional) — their organization's Plex cell name.
   - If provided: MCP URL is `https://<cell>.plexsearch.com/mcp`
   - If not provided (default production): `https://plexsearch.com/mcp`

2. **Authentication method** — how they authenticate with Plex:
   - **OAuth** (recommended): Claude Code opens a browser to sign in to Plex the first time
     it connects. No key goes in the config.
   - **API key**: only if they cannot use OAuth, for example on a headless machine.

3. **Server name** — what to call this MCP entry in their config.
   - Default: `plex` (or `plex-<cell>` if cell-specific)

## Write Configuration

Add an entry to `~/.claude.json` under `mcpServers`:

### OAuth authentication (recommended)

```json
{
  "mcpServers": {
    "plex": {
      "type": "http",
      "url": "https://plexsearch.com/mcp"
    }
  }
}
```

After the restart, run `/mcp`, select the server, and sign in to Plex in the browser.

### API key authentication

```json
{
  "mcpServers": {
    "plex": {
      "type": "http",
      "url": "https://plexsearch.com/mcp",
      "headers": {
        "x-api-key": "YOUR_API_KEY"
      }
    }
  }
}
```

Write the entry with the placeholder `YOUR_API_KEY`. Tell the user to open `~/.claude.json` and
replace the placeholder with their key themselves (Plex Search > Profile > API Key). Do not ask
for the key in the chat, and do not read, print or copy it.

Use `https://<cell>.plexsearch.com/mcp` as the URL if the user gave a cell name.

## Verify Connection

In Claude Code, tell the user to restart Claude Code after writing the config. Then test with:

```
Use the plex resolve tool to look up "aspirin"
```

If the resolve tool returns results, setup is complete.

## Cell-Specific Examples

| Organization | Cell | MCP URL |
|---|---|---|
| Default (production) | — | `https://plexsearch.com/mcp` |
| Acme Corp | `acme` | `https://acme.plexsearch.com/mcp` |

Replace with the customer's actual cell name. The cell name is provided during onboarding.
