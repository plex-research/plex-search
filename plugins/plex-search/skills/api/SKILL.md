---
name: api
description: >
  How to use the Plex Search REST API (plexsearch.com/api, or beta) correctly, with a tested Python client, and
  when to use it instead of the Plex MCP tools. Use it when Plex work is data rather than conversation: batches or
  loops over entities, tables or files, scripts, notebooks or pipelines, exact search settings (categories, top N,
  sim_type, sim_threshold), set members, evidence paths, exports, or checking an AI answer against Plex's ranked
  results, or sending a question to the Plex guide or search-analyst agent from code. Also use it when the user
  mentions the Plex API or PLEX_API_KEY, or asks to update old Plex client code (plex.search, plex.resolve,
  simType). Not needed for one conversational Plex question.
---

# Plex Search REST API

Plex Search is a biomedical knowledge graph (compounds, targets, diseases, pathways, MOAs, RNA profiles,
publications and more). It is reachable two ways, and picking the wrong one is the most common mistake:

- **REST API** (`https://plexsearch.com/api`): structured JSON for code. Fast, exact, repeatable, scales to
  thousands of entities.
- **MCP server** (`https://plexsearch.com/mcp`, tools `resolve`, `guide_agent`, `search_analyst`, `task_result`
  and others; in a session they may be named `mcp__plex__*`, `mcp__plex-beta__*` or a connector ID): an AI
  assistant's front end to the same graph. It returns written answers into the conversation.

## Choosing REST or MCP

Use the **REST API** when any of these is true:

- More than about three entities, or the same question repeated over a list.
- The user wants data: IDs, ranks, counts, tables, a file, a chart, or input for further code.
- The work belongs in a script, notebook or pipeline, or must be repeatable.
- Specific settings matter: categories, top N, `sim_type`, `sim_threshold`, paging.
- You need entity records, set members, evidence paths, networks, exports, or the category list.
- You want to check an AI-written Plex answer against the underlying ranked results.
- The user says "API", or is updating code that calls Plex.

Use the **MCP tools** when the user asks one open research question in conversation, wants a written, cited
answer, and nothing needs to be saved or repeated. Even then, the same agents are available over REST (see
"Asking the guide or the search analyst"), which is better when the answer must be saved or asked across many
entities.

Why this matters: MCP results land in the conversation, so looping MCP `resolve` or `search_analyst` over a list is
slow, burns context and leaves nothing reusable. REST results go to files, and the call is deterministic for the
same inputs and data version. Never resolve a list of terms one MCP call at a time: use `resolve_terms` below.
Don't build a table by copying results out of an agent's prose; run the searches yourself and write the rows.

## First: can you reach the API from here?

REST needs three things: a key, network access to `plexsearch.com`, and Python with `requests` (the scripts use
`uv`, which installs it). Check before planning REST work:

1. **Key.** `PLEX_API_KEY` set in the environment (see Setup). Don't ask for the key to be pasted into the chat.
2. **Network and Python.** Running code at all, and `GET https://plexsearch.com/api/version` answering, which
   needs no key.

If any is missing (common in a claude.ai chat, a sandbox without network access, or a machine where the key isn't
set), say which one, then fall back to the Plex MCP tools for what they can do, and say what that costs: no
files, fewer results, settings that may not be applied exactly. If the user wants the data, give them a script
built on `scripts/plex_api.py` to run where they have a key and network access.

## Setup

**Key.** Read it from the `PLEX_API_KEY` environment variable and send it as the header `x-api-key: <key>`.
Treat it like a password: never print, echo or log it, never put it in a URL (the `api_key` query parameter
exists; don't use it), never pass it on a command line (it lands in shell history), and never paste it into files
you write.

- If `PLEX_API_KEY` is empty in your shell but the user has set it, the app or shell was started before the
  variable existed. Restarting it fixes that. On Windows the bundled client also reads the user-level variable
  directly; in PowerShell, `$env:PLEX_API_KEY = [Environment]::GetEnvironmentVariable("PLEX_API_KEY","User")`
  loads it into the current shell.
- Don't take a key out of an MCP configuration file for REST calls. Those entries usually hold a reference such as
  `${PLEX_API_KEY}`, or a key the REST API may reject.
- No key at all: ask the user to copy it from the Plex Search web app, **Profile → API Key**, and set
  `PLEX_API_KEY` themselves.

**Hosts.**

| Host | Base URL | When |
| --- | --- | --- |
| Production | `https://plexsearch.com/api` | Default. Always for customer-facing work. |
| Beta | `https://beta.plexsearch.com/api` | When the user asks for beta. Newer software, and sometimes different data, IDs and behavior. Has gone offline at night (HTTP 504). |
| Customer cell | `https://<cell>.plexsearch.com/api` | Only when the user names a cell. |

**Check the version, don't assume it.** `GET /api/version` (no key) reports what a host is running
(`plex.version()` or the CLI `version` command). Behavior changes between releases, so when something here
seems wrong, compare against `GET /api/openapi.json` (needs the key), which matches the running server.

## The bundled client (use it rather than writing your own)

`scripts/plex_api.py`, in the `scripts` folder next to this SKILL.md, encodes every rule below: key handling,
polling, retries and rate limits, one-term-per-request resolving, query-string options, client-side category
filtering, paging, the `search_id` hand-off to the result endpoints, CSV output, and reading an agent's answer
from the event stream. It needs only `requests`.

Where the skill is installed varies (a synced claude.ai skill sits in a different folder than one in
`~/.claude/skills`), so don't hard-code a path. Use the directory that contains this SKILL.md; call it
`<skill>` below.

```python
import sys; sys.path.insert(0, r"<skill>/scripts")      # the folder containing this SKILL.md, plus /scripts
from plex_api import Plex

plex = Plex()                     # production; Plex("beta") for beta
ids = plex.resolve_terms(["aspirin", "BRD4", "lung cancer"])     # {term: {"id","title","category","match_type"} | None}
res = plex.search(["unichem:161671"], categories=["target"], top=10)     # server's default similarity
for row in res["results"]["target"]:
    print(row["rank"], row["id"], row["entity"].get("title"))
paths = plex.evidence(None, "entrezgene:5743", search_id=res["search_id"])   # result endpoints take a search_id
answer = plex.ask_analyst("Identify the primary targets of this compound.", ids=["unichem:161671"])  # search analyst
answer = plex.ask_analyst("Summarize the evidence for the top 3.", search_id=res["search_id"])  # same search as res
answer = plex.ask_analyst("What are the primary protein targets of aspirin?")                # guide agent
```

`search()`, `evidence()`, `network()`, `connected()`, `export()` and `ask_analyst()` also take `sim_type=` and
`sim_threshold=`. Pass them only when the user asks for particular settings (or when old code you are updating
used them); see rule 10 below.

```bash
uv run <skill>/scripts/plex_api.py version
uv run <skill>/scripts/plex_api.py resolve aspirin BRD4 "lung cancer"
uv run <skill>/scripts/plex_api.py search unichem:161671 --categories target pathway --top 10
uv run <skill>/scripts/plex_api.py search @ids.txt --each --categories target --top 5 --csv targets.csv
uv run <skill>/scripts/plex_api.py evidence unichem:161671 --target entrezgene:5743
uv run <skill>/scripts/plex_api.py ask "Identify the primary targets of this compound." --ids unichem:161671
uv run <skill>/scripts/plex_api.py ask "What are the primary protein targets of aspirin?"
uv run <skill>/scripts/plex_api.py ask "List the top 3 targets." --search-id <id> --history convo.json
uv run <skill>/scripts/plex_api.py ask "Which has the most direct evidence?" --search-id <id> --history convo.json
uv run <skill>/scripts/plex_api.py --help
```

`@FILE` in place of values reads them from a file, one per line. `--csv FILE` (on `resolve` and `search`) writes
the rows to a CSV; in code, `search_rows(res, query)` and `write_csv(rows, path)` do the same.

**One search per entity.** Passing several IDs to one `search()` call (or the CLI `search`) runs a single
*combined* search with one joint ranking. When the user wants results for each entity (top targets of each of
8 drugs), call `search()` once per ID, or use the CLI's `search --each`.

Every client call returns plain dicts and lists, so save large results to a file and summarize them rather than
printing raw JSON into the conversation.

**Code you hand to the user must run on its own.** Importing `plex_api` from this skill's folder is fine for
your own one-off work in this session. But a script the user will keep, share, commit or run elsewhere (for
example a rewrite of their old Plex code) can't depend on a skill folder, which other machines and colleagues
don't have. Either copy `scripts/plex_api.py` next to their script and import it from there, or write the few
calls they need with `requests`, following the rules below. Mention which you did.

**Long jobs.** First searches of rarely searched IDs can take minutes each, and an agent takes minutes per
question. Write the work as a script that prints a line per entity as it finishes and appends each finished
result to a file (skipping entities already in it when rerun), and run anything likely to exceed two minutes in
the background, so a slow or stuck request never leaves you waiting with no output or loses finished work. The client gives up on one search after 30 minutes
(`Plex(timeout=...)` changes that).

## Rules the API enforces

These held on production and beta at the time of writing. If one fails, check `/api/version` and the live
OpenAPI spec, and tell the user.

1. **Plex IDs come from a lookup, never from your memory.** IDs look like `unichem:161671` (aspirin),
   `entrezgene:23476` (BRD4), `mondo:0008903` (lung cancer). Old forms such as `chembl:CHEMBL25` or
   `compound:CHEMBL25` return 400. ID schemes change between releases and can differ between hosts, so resolve
   on the host you will search, and re-resolve IDs saved from an older run if a search rejects them.
2. **Resolve one term per request.** `POST /api/suggestions` with several terms returns a match for the first
   and nothing for the rest (`["aspirin","BRD4","lung cancer"]` returns only aspirin). One term per request
   resolves all three. Optional query parameters: `category` (e.g. `compound`, `target`, `disease`),
   `organism` (targets), `limit` (candidates), `compact=true`.
3. **Check match quality.** Each match has `match-type`, strongest first: `resolved-definitive`, `resolved`,
   `keyword`, `completion` (prefix), `fts` (full text). Look at the title of anything weaker than `keyword`;
   pass `category` when a term is ambiguous.
4. **Search options go in the query string; the JSON body holds only `ids` (or `search_id`).** Options in the
   body are silently ignored.
5. **Parameter names are snake_case.** `sim_type`, `sim_threshold`, `limit_categories`, `page_size`,
   `find_related`. camelCase (`simType`) returns 400. Unknown body fields (e.g. `instructions`) are ignored
   without an error.
6. **Searches are asynchronous.** `POST /api/search` returns 201 or 202 while computing: send the same request
   again every few seconds until 200. Cached searches return in under a second; a first search takes seconds,
   sometimes minutes for rarely searched IDs. `nocache=true` forces recomputation (slow; avoid).
   `POST /api/search/warm` with `{"ids": [...]}` starts computing ahead of time (202, not in the spec).
7. **Response shape.** `{"results": {category: [item, ...]}, "totals": {category: n}, "search_id", "page_token"}`.
   Each item has `id`, `rank`, `neighborhood`, `neighborhood_size`, `direct_connections` and `entity`
   (fields vary by category; the name is `entity.title`, not `name`; there is no `ordinal`).
8. **Paging.** Repeat the request with `page_token=<value from the last page>` in the query string.
   `search_id` in the body instead of `ids` reuses a finished search.
9. **Categories: filter in your code.** Valid names come from `GET /api/categories` and can differ by host and
   release. Don't rely on `limit_categories` to filter: current servers (10.0.x) return every category whatever
   it says, so keep only the categories you want (the client does this). Category names are singular: `target`,
   not `targets`.
10. **Similarity settings change the results, so don't choose them silently.** By default, compound searches
    include structurally similar compounds, so a compound's top targets can come from its analogs. For aspirin,
    the default puts ESR2 and ESR1 on top; `sim_type=ecfp4&sim_threshold=0.4` puts PTGS2 and PTGS1 there; turning
    expansion off (`sim_type=` empty, or `sim_threshold=1.0`) can leave only a few targets (gefitinib: 2).
    Options: `sim_type` = `sim`, `chem`, `ecfp2`–`ecfp8`, `maccs`, `pubchem`, or empty; ECFP4 thresholds around
    0.3–0.4 are typical. Rule: use the server default unless the user names settings, their old code set them,
    or the instructions for the task specify them. Always say which settings you used, and if the results
    look dominated by analogs (or too sparse), say so and offer an alternative (e.g. ECFP4 at 0.4, or expansion
    off) rather than switching on your own.
11. **Rank is not potency.** `rank` reflects how much connected evidence supports a result. Scores are not
    comparable across categories, and the query's own category is left out unless `find_related=true`.
12. **Be gentle.** Use at most 4 parallel requests (the client caps it there). HTTP 429, 5xx, or a 403 page
    saying the request "could not be satisfied" (CloudFront) mean back off and retry.
13. **Evidence, network, connected and export take a `search_id`.** Run the search first, then send its
    `search_id` (same similarity settings as the search you are following up). These endpoints never start a
    search: the old body `{"search_params": {...}}` returns 400, an unknown or expired `search_id` returns 404,
    and 202 means the search is still running. Their parameters (`target_id`, `export_format`, ...) are refused
    by `/search`.

## Other endpoints

| Need | Call |
| --- | --- |
| Stored record for one ID | `GET /api/entity/{id}` (400 with `unknown_ids` if it doesn't exist) |
| Members of a gene set or compound set | `GET /api/members/{id}` (list of IDs) |
| Path from query IDs to one result | `POST /api/evidence` `{"search_id", "target_id", "limit"?, "datasets_filter"?}` |
| Network or connected entities by category | `POST /api/network` `{"search_id", "target_category"}` / `POST /api/connected` `{"search_id", "category", "datasets_filter"?}` |
| CSV, TSV or Excel file of results | `POST /api/export` `{"search_id", "export_format": "csv" \| "tsv" \| "xlsx", "limit"?}` (every category) |
| Category list | `GET /api/categories` |
| Structure comparison | `POST /api/molecule/compare` (`smiles1`, `smiles2`) |

Full request and response details, more endpoints that work but aren't in the published spec (`/neighbors/{id}`,
`/entities`, `/molecule/match/batch`, `/search/warm`, `/datasets`), and production/beta differences:
`references/endpoints.md`. Read it before using an endpoint not covered above.

## Asking the guide or the search analyst

Plex has written-answer agents, the same ones behind the MCP tools `guide_agent` and `search_analyst`. Use
`Plex.ask_analyst()` or the CLI `ask` command to send them a prompt and get the final answer as text.

| Agent | Use it when | How |
| --- | --- | --- |
| Search analyst | The question is about specific Plex IDs ("primary targets of this compound") | `ask_analyst(question, ids=[...])`; CLI `ask "..." --ids ...` |
| Search analyst, on a search you ran | You already ran `search()` with the settings you want and have its `search_id` | `ask_analyst(question, search_id=...)`; CLI `ask "..." --search-id ...` |
| Guide | A free-form question with no IDs; it resolves names and runs its own searches | `ask_analyst(question)`; CLI `ask "..."` |

- **When you need both data and a written answer, search first, then ask about that search.** Run `search()`
  with the settings you want, save its rows, then call `ask_analyst(question, search_id=res["search_id"])`. The
  analyst works from exactly that search, so its prose and your table come from the same results and settings.
  Asking with `ids` instead runs a fresh search inside the agent; that matches only if you pass the same settings.
- **Follow-up questions: resend the conversation.** The server keeps no memory between calls, so a follow-up
  ("which of those has the most direct evidence?") must carry the earlier turns. Pass the same list as
  `history=` on every call; the client sends it before the new question and appends each answer:
  ```python
  convo = []
  plex.ask_analyst("List the top 3 targets.", search_id=sid, history=convo)
  plex.ask_analyst("Which of those has the most direct evidence?", search_id=sid, history=convo)
  ```
  On the CLI, `--history convo.json` does the same through a file. Keep the same `search_id` (or `ids`) and the
  search analyst for the whole conversation. The `history_id` parameter does not replace this: in tests, a
  follow-up sent with only a `history_id` had no memory of the earlier turn.
- **Follow-ups about a search go to the search analyst, not the guide.** The guide can't see a `search_id` (it
  answers that there are no search results) and, given the analyst's earlier answer, disowns it. Use the guide
  only for a new free-form question it answers with its own searches.
- **Don't use the server's own default agent.** Without `ids` and without `agent=`, the server answers with its
  `help` agent, which never searches and answers from model knowledge, sometimes with invented IDs. The client
  asks for `agent=guide` in that case; if you call the endpoint yourself, pass `agent=guide`.
- **Similarity settings.** The search analyst takes `sim_type` / `sim_threshold` as URL parameters, like a
  search, and analyzes a search run with them; with a `search_id`, it analyzes that search as it was run. The
  guide picks its own settings, so for the guide state them in the question ("Use ecfp4 similarity with a
  threshold of 0.4"). The client does the right one when you pass `sim_type=` / `sim_threshold=`.
- Expect one to a few minutes per question. The answer is Markdown with Plex ID links, and may mark statements
  from the model's general knowledge with `<llm-training>…</llm-training>`. Agents may ignore a requested output
  format (e.g. JSON), so parse their answer defensively; for a repeatable pipeline, prefer `search()` plus your own
  analysis.

The mechanics, if you must write it yourself:

1. `POST /api/chat?stream=true&agent=<guide|search-analyst>` (older servers: `POST /api/search?stream=true`) with
   body `{"ids" or "search_id": ..., "messages": [{"role": "user", "content": "<question>"}]}` (no `ids` or
   `search_id` for the guide). Always pass `agent`: without it, a request with no `ids`, even one with a
   `search_id`, goes to `help`. `content` may be a string or a list of blocks (`{"text": ...}`, documents,
   images). Search parameters such as `sim_type` go in the query string. The reply is 201 with a `stream_id`.
   For a follow-up, put the earlier turns in `messages` (user, assistant, …, then the new user question). A 409
   means that conversation still has a turn running; wait a few seconds and retry.
2. Read `GET /api/stream/{stream_id}` with `Accept: text/event-stream`. The agent writes several messages
   (planning, tool calls). The answer is the text of the last assistant message: collect `content_block_delta`
   text after each `message_start`, and stop at a `message_stop` whose `stopReason` is `end_turn`.
   `content_block_start` events with `toolUse.name` show the searches it runs.
   Where event streams are blocked, poll `GET /api/stream/{stream_id}?mode=poll&last_event_id=...` instead.
3. `DELETE /api/stream/{stream_id}` stops the turn and any sub-agents (`plex.cancel(stream_id)`).
   `POST /api/agent/{agent_id}/cancel` is deprecated.

## The live spec is authoritative

`GET /api/openapi.json` (needs the key; browsable at `/api/ui/`) matches the running server. If anything here,
or on the public developer page, disagrees with it, trust the spec, and tell the user which rule above no longer
holds.
