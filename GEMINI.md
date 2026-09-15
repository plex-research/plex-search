# Plex Search MCP Tools

Connect to the Plex Search scientific research platform via MCP.

## Setup

Add Plex as an MCP server in your Gemini CLI config:
- Production: `https://plexsearch.com/mcp`
- Customer cell: `https://<cell>.plexsearch.com/mcp`

Authentication: API key via `x-api-key` header, or OAuth.

## Available Tools

### resolve
Convert entity names to Plex IDs. Required before `search_analyst`, optional before `guide_agent`.

- `terms`: array of names (gene symbols, compound names, SMILES, ChEMBL IDs)
- `category` (optional): `"compound"`, `"target"`, `"gds"` (RNA profiles, includes Perturb-Seq), `"proteomic-profile"` (proteomic profiles, spans `moaa`/`decrypte`)

Category notes:
- `gds` returns expression profile records, not gene targets. There is no separate `gwps`
  category — Perturb-Seq profiles are returned under `gds`.
- `proteomic-profile` returns proteomic profile records, not compound entities

Match quality: `resolved-definitive` > `resolved` > `keyword` > `completion` > `fts`

### guide_agent
Exploratory research assistant. Accepts natural language queries, resolves entities internally, runs iterative search loops. Long-running: typically 5–30 minutes, but complex queries may run for hours. **Returns a task stub immediately — poll via `task_result`.**

- `query`: natural language research question
- `ids` (optional): pre-resolved Plex IDs
- `limit_categories` (optional): restrict to specific data categories

### search_analyst
Structured analysis over pre-executed search results. Requires valid Plex IDs from `resolve`. All IDs must be same category. Long-running: typically 1–2 minutes, but complex queries may run longer. **Returns a task stub immediately — poll via `task_result`.**

- `query`: what to analyze
- `ids`: Plex IDs from resolve
- `sim_threshold` (optional): similarity cutoff (default 0.75 for compounds)
- `sim_type` (optional): `"sim"` (Tanimoto) or `"ecfp4"` (Morgan, threshold ~0.30). Set `""` for exact only.
- `find_related` (optional): discover related entities beyond direct matches

### task_result
Poll for the result of a long-running `guide_agent` or `search_analyst` call that returned a task stub (`{"taskId": ..., "status": "working"}`). Prefer running `plex_task_run.py` (see Task Polling below) over polling this manually — a manual loop is unreliable for queries that outlast a single turn.

- `task_id`: the `taskId` from the task stub
- Poll at most once every 60 seconds — don't tight-loop
- If still `"working"` after a few polls within the same turn, stop and let the user know rather than continuing to poll

## Task Polling

`guide_agent` and `search_analyst` return a task stub immediately: `{"taskId": "...", "status": "working", "message": "..."}`. Don't poll `task_result` yourself turn by turn — run the submit+poll loop as a background script instead:

```bash
uv run plugins/plex-search/skills/background-task/scripts/plex_task_run.py \
  --tool search_analyst --cell beta \
  --args '{"query": "...", "ids": [...]}'
```

Requires `PLEX_API_KEY` in the environment (or pass `--api-key`) — same value used for the
`x-api-key` header. Requires `uv`; on Windows without `uv`, use
`py -3 -m pip install --user "fastmcp>=2.14,<3"` then invoke the script with `py -3` instead.
Prints the final JSON payload to stdout when it completes, fails, or times out — run it in the
background (e.g. `&`, a job-control mechanism, or your agent's background-execution feature) so
it isn't tied to a single turn.

If you already have a `taskId` from a direct call, resume polling it instead of resubmitting:
`uv run .../plex_task_run.py --resume-task-id <taskId> --cell beta`.

Manual `task_result(task_id=...)` polling still works for one-off checks expected to finish in
under ~2 minutes.

## Workflows

**Exploratory**: `guide_agent(query="What targets are associated with EGFR inhibitors?")`

**Structured**: `resolve(terms=["imatinib"], category="compound")` → `search_analyst(query="...", ids=[...])`