# Plex Search REST API: endpoint reference

Base URLs: `https://plexsearch.com/api` (production) and `https://beta.plexsearch.com/api` (beta). Every call needs
the header `x-api-key: <PLEX_API_KEY>` except `GET /version`.

Versions change often. Check what a host runs with `GET /version`, and when something below disagrees with the
server, trust `GET /openapi.json` (needs the key; also browsable at `/api/ui/`). Last checked against production
10.0.97 and beta 10.0.100.

## Contents
1. Resolve: `/suggestions`
2. Search: `/search`
3. Records: `/entity`, `/members`, `/entities`, `/neighbors`
4. Result endpoints: `/evidence`, `/network`, `/connected`, `/export`
5. Metadata: `/version`, `/categories`, `/datasets`
6. Molecules: `/molecule/compare`, `/molecule/match/batch`
7. Agents (chat) and streams: `/chat`, `/stream`
8. Production vs beta
9. Errors

## 1. Resolve: `POST /suggestions`

Body `{"terms": ["<one term>"]}`. Query parameters: `category`, `organism` (targets), `tax_id`, `limit`,
`compact=true` (smaller records), `imap`.

- Send **one term per request**. With several terms the server returns a match for the first only; the other
  entries come back with no `id`.
- With one term the reply is a list of candidates, best first. Without `compact`: `{"id", "match-term",
  "match-type", "match-field", "match-value", "entity": {...}}`. With `compact=true`: `{"match-term", "id",
  "category", "title", "description"?}` at the top level.
- `match-type`, strongest first: `resolved-definitive` (exact, e.g. a SMILES or a Plex ID), `resolved`, `keyword`,
  `completion` (prefix), `fts` (full text). `match-score` appears only on definitive matches.
- No match: an empty list.
- Accepted inputs: names and aliases, gene symbols, SMILES, InChI, ChEMBL IDs (`CHEMBL941` → imatinib), Plex IDs.
- `category=gds` returns RNA-profile records (including Perturb-Seq), and `category=proteomic-profile` returns
  proteomic-profile records, not genes or compounds.
- `GET /suggestions?terms=...` also works, with the same parameters.

Examples (production and beta): aspirin → `unichem:161671`; imatinib → `unichem:411915`; BRD4 →
`entrezgene:23476`; EGFR (category target) → `entrezgene:1956`; lung cancer → `mondo:0008903`. Disease IDs were
`opentargets:MONDO_...` on older production builds; re-resolve saved IDs that a search rejects.

## 2. Search: `POST /search`

Body: `{"ids": [...]}` or `{"search_id": "<from an earlier search>"}`. Everything else is a **query parameter**:

| Parameter | Meaning |
| --- | --- |
| `limit_categories` | Categories to return; repeat it for several. Current servers (10.0.x) return every category anyway, so filter in code. |
| `page_size` | Results per category in this page. |
| `page_token` | Next page; from the previous response. |
| `sim_type` | `sim`, `chem`, `ecfp2`, `ecfp4`, `ecfp6`, `ecfp8`, `maccs`, `pubchem`, `default`; empty string disables analog expansion. |
| `sim_threshold` | 0–1. Typical: 0.75 for `sim`, about 0.3–0.4 for `ecfp4`. 1.0 = identical compounds only. |
| `sim_limit`, `sim_method` (`tanimoto`, `tversky`, `euclid-sub`), `sim_substructure`, `min_expansion` | Finer similarity control. |
| `find_related=true` | Include the query's own category in the results. |
| `direct_connection_id` | Only results directly connected to this ID. |
| `neighborhood` | Only results in this community. |
| `full` | Entity metadata. |
| `nocache=true` | Recompute (slow). |
| `wait=true` | Answer at once from cache; 404 if the search isn't cached. |
| `imap`, `xf`, `indirect`, `density_expansion`, `ranking_metric` | Advanced. |

`target_id`, `target_category`, `category`, `datasets_filter` and `export_format` are refused here (400); they
belong to the result endpoints (section 4). `limit` is deprecated and ignored (use `page_size`).
`GET /search?ids=...` also runs a search.

Polling: the first replies are 201/202 `{"status", "search_id", "progress", ...}`; send the identical request again
every few seconds until 200. `stream=true` returns `{"stream_id"}` and delivers `search_update` / `search_results`
events on `/stream/{stream_id}`; polling is simpler.

`POST /search/warm` with `{"ids": [...]}` replies 202 `{"status": "warming"}` and starts the computation so a later
search is fast. It is not in the published spec.

200 response:

```json
{"status": 200,
 "results": {"target": [{"id": "entrezgene:5743", "rank": 0.70, "neighborhood": 1, "neighborhood_size": 4073,
                         "direct_connections": 5, "entity": {"id": "...", "category": "target", "title": "...",
                                                             "gene_symbol": "PTGS2", "organism": "Homo sapiens"}}]},
 "totals": {"target": 203}, "search_id": "...", "page_token": "...", "params": {...}, "datasets_used": [...]}
```

`totals` gives the full count per category before `page_size`. A response holds every category (up to
`page_size` rows each, 500 by default, hundreds of KB).

Entity fields by category (examples): compound `smiles`, `inchikey`, `inchi`, `iupac`, `aliases`, `approvals`,
`description`; target `gene_symbol`, `organism`, `tax_id`, `accession`; disease `aliases`, `description`; moa
`mechanism`, `direct`, `efficacy`; gds `drug`, `cell_line`, `concentration`, `regulation`.

## 3. Records

- `GET /entity/{id}`: the stored record. Unknown ID → 400 `{"error": "Unrecognized Plex IDs", "data":
  {"unknown_ids": [...]}}`. Optional `imap`.
- `GET /members/{id}`: list of member IDs of a set (gene set, compound set, pathway).
- `POST /entities?partial=true` with a JSON list of IDs returns `{"entities": [...]}`. Not in the published spec;
  prefer `GET /entity/{id}` per ID.
- `GET /neighbors/{id}`: a flat list of every directly connected ID (aspirin: about 24,000), all categories mixed,
  no ranks. An unknown ID returns `[]`, not an error, so resolve IDs first. Takes no `limit` or `category`
  parameter (400). Not in the published spec. For ranked or category-specific neighbors, run a search.

## 4. Result endpoints (take a `search_id`)

Since the 2026-10 API change (PLEX-6260/6261), these take the `search_id` of a search you already ran, never IDs.
The old body `{"search_params": {...}}` returns 400 ("Additional properties are not allowed"). They never start a
search: an unknown or expired `search_id` → 404; a search still running → 202 with its `search_id` (send again).
Run the search with the settings you want first; the `search_id` carries them.

- `POST /evidence` `{"search_id", "target_id": "<result id>", "limit"?: n, "datasets_filter"?: [...],
  "direct_connection_id"?, "export_format"?: "csv" | "tsv" | "xlsx"}` →
  `{"paths": [[{"type": "node", "entity": {...}}, {"type": "multiedge", "content": ...}, {"type": "node", ...}]]}`.
  Example: aspirin → (analog salsalate) → PTGS2.
- `POST /network` `{"search_id", "target_category": "disease", "datasets_filter"?: [...],
  "direct_connection_id"?}` → `{"graph": ...}`.
- `POST /connected` `{"search_id", "category": "disease", "datasets_filter"?: ["clinicaltrials"]}` →
  `{"ids": [...]}`.
- `POST /export` `{"search_id", "export_format": "csv" | "tsv" | "xlsx" | "graphml" | "gexf" | "png" | "svg" |
  "eps" | "pdf", "limit"?: n, "labels"?, "direct_connection_id"?}` → the file. Holds every category, `limit` rows
  each; CSV starts with a "Search URL" line, then a header row: Rank, ID, Community, Name, Category, ... For a
  table of chosen categories, build it from `/search` results instead.

`datasets_filter` applies only to these endpoints.

## 5. Metadata

- `GET /version` (no key): `version`, `ai_models_available`, `ai_model_default`, `sim_types_available`, and more.
- `GET /categories`: an object keyed by category name (skip `_default`), with `name`, `tab_name`, `description`.
- `GET /datasets`: an object keyed by dataset id (skip `_default`). Works, but isn't in the published spec.

## 6. Molecules

- `POST /molecule/compare` `{"smiles1": "...", "smiles2": "..."}` → maximum-common-substructure comparison.
  (`molecule1`/`molecule2` → 400.)
- `POST /molecule/match/batch` `{"molecules": ["<smiles>", ...], "query": "<smiles or SMARTS>"}` →
  `{"matches": [<indexes of molecules containing the query>]}`. A substructure filter; not in the published spec.

## 7. Agents (chat) and streams

- `POST /chat?stream=true` (older builds: `POST /search?stream=true`) with body `{"ids"?: [...], "search_id"?: "...",
  "messages": [{"role": "user" | "assistant", "content": "<text>" | [blocks]}]}`. Blocks: `{"text"}`,
  `{"document": {"name", "format", "source": {"bytes"}}}`, `{"image": ...}`, `{"toolUse"}`, `{"toolResult"}`.
  The search parameters `/search` takes (`sim_type`, `sim_threshold`, ...) go in the query string and set the
  search the analyst works on; the search analyst applied them in testing (ECFP4 0.4 on aspirin gave the same
  top 5 as the ECFP4 search).
- Chat query parameters: `agent` (enum `help`, `guide`, `search-analyst`, `coach`; anything else → 400),
  `model`, `temperature`, `top_p`, `top_k`, `use_markdown`, `history_id` (continue a saved conversation),
  `auto_compact`, and web-app parameters (`fork_of`, `fork_base`, `user_node_id`, `parent_node_id`, `resume`,
  `source`). `role` is the deprecated name for `agent`.
- Always pass `agent`. Without it, a request with no `ids` gets `help`, also when it carries only a `search_id`:
  reply 200 `{"status","role","agent":"help","agent_id","content":[{"text"}],"metadata":{...},"stopReason"}`, no
  stream and no search. Its `metadata.system_prompt` is very large; don't print it. `guide` and
  `search-analyst` stream.
- Streaming reply: 201 `{"status": 201, "stream_id": "...", "conversation_id"?, "history_id"?,
  "history_persisted"?}`. The conversation fields appear when the turn belongs to a saved conversation.
  409 when that conversation already has a live turn.
- **Follow-up questions (tested 2026-11-25, production):** resend the whole conversation in `messages`
  (earlier user and assistant turns, then the new question) with the same `search_id` and
  `agent=search-analyst`. The analyst answered in context and re-checked the same search. `history_id` did not
  give memory over the API: the reply's `conversation_id` equalled the `history_id` sent, but a follow-up with only
  the new message (with or without the `search_id`) knew nothing of the earlier turn. A follow-up on the same
  `history_id` sent right after the first turn ends can get 409; it succeeded about 5 s later.
- **The guide does not use `search_id`:** asked about a search by `search_id`, it replied that the conversation
  had no search results, and called no tools. Given the search analyst's earlier answer in `messages`, it said it
  could not find the search behind that answer and told the user to disregard it.
- `GET /stream/{stream_id}` with `Accept: text/event-stream` (or `mode=sse`). Events: `message_start`,
  `content_block_start` (tool calls show as `{"start": {"toolUse": {"name": "fetch_results"}}}`),
  `content_block_delta` (`delta.text`, or `delta.toolUse.input` for tool arguments), `content_block_stop`,
  `message_stop` (`stopReason`: `tool_use` or `end_turn`), `message`, `metadata` (token usage),
  `search_results`, `ping`, `heartbeat`, and `error` / `interrupt` on failure. Several assistant messages arrive;
  the answer is the last one, ending with `stopReason: end_turn`.
- Polling instead of SSE: `Accept: application/json` or `mode=poll` returns queued events as an array; pass
  `last_event_id` to continue and `timeout` (seconds, at most about 25) to long-poll. `GET /stream/probe` tells
  you whether `text/event-stream` gets through a proxy. `GET /stream/{id}/sse` is an SSE variant that resumes
  after a dropped connection.
- Stop a turn: `DELETE /stream/{stream_id}` (or a conversation id) → `{"cancelled": true, "turn": ...}`; it also
  stops sub-agents. Optional `turn` precondition (409 if another turn is live). `POST /agent/{agent_id}/cancel`
  is deprecated.
- The answer is Markdown with links like `[Aspirin](unichem:161671)` and external source links; statements from
  model knowledge may be wrapped in `<llm-training>...</llm-training>`.

## 8. Production vs beta

Beta runs newer software than production and has at times had different categories, ID schemes and endpoints. At
the last check (production 10.0.97, beta 10.0.100) the two published the same endpoints and categories and
resolved the same IDs. Don't assume that holds: check `/version` and `/categories` on the host you use, and
resolve IDs there. Beta has returned 504 at night when offline. `PLEX_API_KEY` works on both.

## 9. Errors

| Status | Meaning |
| --- | --- |
| 400 `Invalid query ID(s)` / `Unrecognized Plex IDs` | ID doesn't exist on this host; resolve it. |
| 400 on a parameter, or "Additional properties are not allowed" | Misspelled, camelCase or retired parameter (e.g. `search_params` on a result endpoint). |
| 401 `Missing credentials` / `Invalid credentials` | No key, or wrong key. |
| 403 "could not be satisfied" (CloudFront page) | Rate limit; back off, use fewer parallel requests. |
| 404 | Endpoint not on this host, or (result endpoints) unknown or expired `search_id`. |
| 429, 5xx | Retry with backoff; 504 on beta can mean it is offline. |
