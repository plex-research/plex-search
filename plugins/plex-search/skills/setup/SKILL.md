---
name: setup
description: >
  Connect to the Plex Search MCP server. In Claude Code, walks through server URL,
  authentication method (API key or OAuth), and writes the mcpServers config entry.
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
   - **API key**: they have an `x-api-key` value to include as a header
   - **OAuth**: they use OAuth (no additional config needed in the MCP entry)

3. **Server name** — what to call this MCP entry in their config.
   - Default: `plex` (or `plex-<cell>` if cell-specific)

## Write Configuration

Add an entry to `~/.claude.json` under `mcpServers`:

### API key authentication

```json
{
  "mcpServers": {
    "plex": {
      "type": "http",
      "url": "https://plexsearch.com/mcp",
      "headers": {
        "x-api-key": "<their-api-key>"
      }
    }
  }
}
```

### OAuth authentication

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
