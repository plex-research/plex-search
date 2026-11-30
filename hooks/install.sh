#!/bin/bash
# Plex Search MCP — universal installer
# Writes MCP server config for Claude Code, ChatGPT desktop, or any tool using ~/.claude.json
#
# Usage:
#   bash <(curl -s https://raw.githubusercontent.com/plex-research/plex-search/main/hooks/install.sh)
#   bash hooks/install.sh
#   bash hooks/install.sh --cell acme --auth apikey --key YOUR_KEY
#   PLEX_API_KEY=YOUR_KEY bash hooks/install.sh --cell acme --auth apikey   # avoids shell history
#   bash hooks/install.sh --remove             # removes the default "plex" entry
#   bash hooks/install.sh --remove plex-acme   # removes a specific named entry
set -e

CELL=""
AUTH=""
API_KEY=""
REMOVE=false
REMOVE_NAME=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --cell)   CELL="$2"; shift 2 ;;
    --auth)   AUTH="$2"; shift 2 ;;
    --key)    API_KEY="$2"; shift 2 ;;
    --remove)
      REMOVE=true
      shift
      if [[ $# -gt 0 && "$1" != --* ]]; then
        REMOVE_NAME="$1"
        shift
      fi
      ;;
    --help|-h)
      echo "Usage: install.sh [--cell CELL] [--auth apikey|oauth] [--key API_KEY]"
      echo "       install.sh --remove [SERVER_NAME]"
      echo ""
      echo "  --cell    Customer cell name (e.g. acme). Omit for default production."
      echo "  --auth    Authentication method: apikey or oauth"
      echo "  --key     API key value (required if --auth apikey; or set PLEX_API_KEY"
      echo "            in the environment instead, to avoid landing in shell history)"
      echo "  --remove  Remove a previously installed MCP server entry from"
      echo "            ~/.claude.json instead of installing. SERVER_NAME defaults"
      echo "            to 'plex' (or 'plex-<cell>' if --cell is also given)."
      exit 0 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

if [ "$REMOVE" = true ]; then
  if [ -z "$REMOVE_NAME" ]; then
    if [ -n "$CELL" ]; then
      REMOVE_NAME="plex-${CELL}"
    else
      REMOVE_NAME="plex"
    fi
  fi

  CONFIG="$HOME/.claude.json"
  if [ ! -f "$CONFIG" ]; then
    echo "No $CONFIG found — nothing to remove."
    exit 0
  fi

  export CONFIG_PATH="$CONFIG"
  export REMOVE_NAME
  FOUND=$(node -e "
    const fs = require('fs');
    const config = JSON.parse(fs.readFileSync(process.env.CONFIG_PATH, 'utf8'));
    const name = process.env.REMOVE_NAME;
    if (!config.mcpServers || !(name in config.mcpServers)) {
      console.log('false');
    } else {
      delete config.mcpServers[name];
      fs.writeFileSync(process.env.CONFIG_PATH, JSON.stringify(config, null, 2) + '\n');
      console.log('true');
    }
  ")
  if [ "$FOUND" = "true" ]; then
    echo "Removed '$REMOVE_NAME' from $CONFIG"
  else
    echo "No entry named '$REMOVE_NAME' found in $CONFIG — nothing to remove."
  fi
  exit 0
fi

# Interactive prompts if not provided via flags
if [ -z "$CELL" ]; then
  echo "Plex Search MCP Setup"
  echo "====================="
  echo ""
  read -rp "Customer cell name (press Enter for default production): " CELL
fi

if [ -n "$CELL" ]; then
  MCP_URL="https://${CELL}.plexsearch.com/mcp"
  SERVER_NAME="plex-${CELL}"
else
  MCP_URL="https://plexsearch.com/mcp"
  SERVER_NAME="plex"
fi

if [ -z "$AUTH" ]; then
  echo ""
  echo "Authentication method:"
  echo "  1) API key (x-api-key header)"
  echo "  2) OAuth (no key needed)"
  read -rp "Choose [1/2]: " AUTH_CHOICE
  case "$AUTH_CHOICE" in
    1) AUTH="apikey" ;;
    2) AUTH="oauth" ;;
    *) echo "Invalid choice"; exit 1 ;;
  esac
fi

if [ "$AUTH" = "apikey" ] && [ -z "$API_KEY" ] && [ -n "$PLEX_API_KEY" ]; then
  API_KEY="$PLEX_API_KEY"
fi

if [ "$AUTH" = "apikey" ] && [ -z "$API_KEY" ]; then
  read -rsp "API key (hidden; or set PLEX_API_KEY to skip this prompt): " API_KEY
  echo ""
  if [ -z "$API_KEY" ]; then
    echo "API key required for apikey auth"
    exit 1
  fi
fi

# Require node for safe JSON merging
if ! command -v node >/dev/null 2>&1; then
  echo "ERROR: 'node' is required to safely merge config into settings files."
  echo "       Install Node.js from https://nodejs.org and re-run."
  exit 1
fi

echo ""
echo "Server: $SERVER_NAME"
echo "URL:    $MCP_URL"
echo "Auth:   $AUTH"
echo ""

# Build MCP server entry as JSON. Values go through env vars (process.env), never
# string-interpolated into the JS source — a key/cell containing a quote or
# backslash would otherwise break out of the JS string literal and execute as code.
export MCP_URL SERVER_NAME API_KEY AUTH
if [ "$AUTH" = "apikey" ]; then
  MCP_ENTRY=$(node -e "
    console.log(JSON.stringify({
      type: 'http',
      url: process.env.MCP_URL,
      headers: { 'x-api-key': process.env.API_KEY }
    }))
  ")
else
  MCP_ENTRY=$(node -e "
    console.log(JSON.stringify({
      type: 'http',
      url: process.env.MCP_URL
    }))
  ")
fi

# Write to Claude Code config (~/.claude.json)
write_claude_config() {
  local CONFIG="$HOME/.claude.json"
  export MCP_ENTRY_JSON="$MCP_ENTRY"
  if [ -f "$CONFIG" ]; then
    cp "$CONFIG" "$CONFIG.bak"
    if ! node -e "
      const fs = require('fs');
      const config = JSON.parse(fs.readFileSync(process.env.CONFIG_PATH, 'utf8'));
      config.mcpServers = config.mcpServers || {};
      config.mcpServers[process.env.SERVER_NAME] = JSON.parse(process.env.MCP_ENTRY_JSON);
      fs.writeFileSync(process.env.CONFIG_PATH, JSON.stringify(config, null, 2) + '\n');
    " CONFIG_PATH="$CONFIG"; then
      echo "ERROR: failed to update $CONFIG — original restored from $CONFIG.bak" >&2
      mv "$CONFIG.bak" "$CONFIG"
      exit 1
    fi
    echo "  Updated $CONFIG (previous version backed up to $CONFIG.bak)"
  else
    node -e "
      const fs = require('fs');
      const config = { mcpServers: { [process.env.SERVER_NAME]: JSON.parse(process.env.MCP_ENTRY_JSON) } };
      fs.writeFileSync(process.env.CONFIG_PATH, JSON.stringify(config, null, 2) + '\n');
    " CONFIG_PATH="$CONFIG"
    echo "  Created $CONFIG"
  fi
  chmod 600 "$CONFIG"
}

write_claude_config

echo ""
echo "Done. Restart Claude Code, then test with:"
echo "  Use the plex resolve tool to look up \"aspirin\""
echo ""
echo "For other tools (ChatGPT, Gemini, etc.), add this MCP server manually:"
echo "  URL:  $MCP_URL"
echo "  Type: HTTP"
if [ "$AUTH" = "apikey" ]; then
  echo "  Header: x-api-key: <your API key>"
fi