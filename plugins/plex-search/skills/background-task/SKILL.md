---
name: background-task
description: >
  Run long-running Plex tools (guide_agent, search_analyst) to completion without
  manually polling task_result turn by turn. Use whenever you are about to call
  guide_agent or search_analyst and expect the query to take more than ~2 minutes,
  or after receiving a task stub ({"status": "working", "taskId": ...}) from either
  tool and you want the final result instead of polling it yourself.
---

# Running Plex Background Tasks

`guide_agent` and `search_analyst` always return a task stub immediately — never a
direct result. The documented client pattern is calling `task_result(task_id=...)`
every 30-60s until it stops returning `"working"`. Don't do that yourself turn by
turn — it's unreliable in practice: the polling loop competes with everything else
in the conversation, and long queries (guide_agent can run 30+ minutes) outlast
what any single turn or conversation can wait on.

Instead, delegate the whole submit+poll loop to a script and run it in the
background.

## Prerequisites

This skill is part of the `plex-search` plugin, and the script it runs is in this skill's own
`scripts/` directory. In the commands below, `/path/to/plugins/plex-search/` stands for the
installed plugin's root directory. If this skill or the script is not available (for example
only the `search` and `resolve` skills were installed), tell the user the full `plex-search`
plugin needs to be installed instead of improvising a replacement.

Runtime requirements: `uv` (below), `PLEX_API_KEY` in the environment (or `--api-key`), outbound
HTTPS access to `plexsearch.com` (or `<cell>.plexsearch.com`), and a Bash tool that can run
commands with `run_in_background: true`.

Requires [`uv`](https://docs.astral.sh/uv/getting-started/installation/) — the script's
shebang (`#!/usr/bin/env -S uv run --script`) uses `uv`'s inline PEP 723 dependency block to
install `fastmcp` on first run, no separate `pip install` step needed. This works as-is on
macOS/Linux/WSL.

**Windows without `uv`:** the shebang form doesn't work, and the `python`/`python3` aliases
often resolve to non-functional Microsoft Store stubs. Use the Python launcher instead:

```powershell
py -3 -m pip install --user "fastmcp>=2.14,<3"
py -3 /path/to/plugins/plex-search/skills/background-task/scripts/plex_task_run.py \
  --tool guide_agent --args '{"query": "..."}'
```

## How to use it

Call the wrapper script via the Bash tool with `run_in_background: true`:

```bash
uv run /path/to/plugins/plex-search/skills/background-task/scripts/plex_task_run.py \
  --tool search_analyst \
  --args '{"query": "Analyze bioactivity profile of aspirin", "ids": ["unichem:161671"]}'
```

- Requires `PLEX_API_KEY` in the environment (or pass `--api-key`). Same value
  used for the `x-api-key` header when the user set up the MCP connection — see the
  `setup` skill in this plugin.
- `--cell` builds `https://<cell>.plexsearch.com/mcp`; omit for prod, or pass
  `--url` for a fully custom endpoint.
- The script submits the tool call, then loops on `task_result` (default: every
  30s) entirely in the subprocess — no LLM turn is needed to keep it going. It
  gives up after 3600s (1h) for `search_analyst`, 14400s (4h) for `guide_agent`
  (override with `--max-wait`).
- Prints the final JSON payload to stdout when it completes, fails, or times out.

Because it runs via `run_in_background`, you get a completion notification when
it's done — whether that's 20 seconds or 40 minutes later — instead of blocking
the turn or needing to remember to check back.

## If you already have a taskId

If a direct `guide_agent`/`search_analyst` call (not through this script) already
returned a task stub and you'd rather not resubmit, resume polling it directly:

```bash
uv run .../plex_task_run.py --resume-task-id <taskId>
```

## When NOT to use this

- `resolve` — always inline, never a task; call it directly.
- Queries you're confident will finish in well under 2 minutes — a direct tool
  call is simpler and you'll see the task stub resolve almost immediately anyway.

## Presenting results

Once the script returns the final payload, present it to the user following the
citation/evidence rules in the `search` skill — don't drop IDs, assay references,
or citations from the `result` field.
