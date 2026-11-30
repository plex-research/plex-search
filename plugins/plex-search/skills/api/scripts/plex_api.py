#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["requests"]
# ///
"""
Client for the Plex Search REST API (production plexsearch.com by default, or beta).

Library:
    from plex_api import Plex
    plex = Plex()                       # or Plex("beta"), Plex("https://<cell>.plexsearch.com")
    plex.resolve_terms(["aspirin", "BRD4"])
    plex.search(["unichem:161671"], categories=["target"], top=10, sim_type="ecfp4", sim_threshold=0.4)
    plex.ask_analyst("Identify the primary targets of this compound.", ids=["unichem:161671"])

    sid = plex.search(["unichem:161671"], categories=["target"])["search_id"]
    plex.evidence(None, "entrezgene:5743", search_id=sid)       # result endpoints take a search_id

    convo = []                                                  # follow-ups: same list, same search_id
    plex.ask_analyst("List the top 3 targets.", search_id=sid, history=convo)
    plex.ask_analyst("Which of those has the most direct evidence?", search_id=sid, history=convo)

CLI:  plex_api.py [--host prod|beta|URL] {resolve,search,entity,members,categories,evidence,export,ask,version} ...
      plex_api.py search @ids.txt --each --categories target --top 5 --csv targets.csv   (IDs from a file)

Key: $PLEX_API_KEY (on Windows, the user-level variable is used when the process environment lacks it).
The key is sent as the x-api-key header and never printed.
"""
import argparse
import csv
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import requests

HOSTS = {"prod": "https://plexsearch.com", "production": "https://plexsearch.com",
         "beta": "https://beta.plexsearch.com"}
RETRY_STATUSES = {429, 500, 502, 503, 504}


class PlexError(RuntimeError):
    pass


def api_key():
    """PLEX_API_KEY from the environment, or (Windows) from the user-level environment in the registry."""
    key = os.environ.get("PLEX_API_KEY", "").strip()
    if not key and sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                key = str(winreg.QueryValueEx(k, "PLEX_API_KEY")[0]).strip()
        except OSError:
            key = ""
    if not key:
        raise PlexError("PLEX_API_KEY is not set. Copy the key from Plex Search > Profile > API Key "
                        "and save it as the PLEX_API_KEY environment variable.")
    return key


def base_url(host=None):
    host = (host or os.environ.get("PLEX_HOST") or "prod").strip()
    host = HOSTS.get(host.lower(), host)
    if "://" not in host:
        host = ("http://" if host.startswith(("localhost", "127.0.0.1")) else "https://") + host
    host = host.rstrip("/")
    return host if host.endswith("/api") else host + "/api"


class Plex:
    def __init__(self, host=None, key=None, timeout=1800, retries=5, workers=4):
        self.base = base_url(host)
        self.timeout, self.retries, self.workers = timeout, retries, max(1, min(workers, 4))
        self.s = requests.Session()
        self.s.headers.update({"x-api-key": key or api_key(), "content-type": "application/json",
                               "user-agent": "plex-api-skill/1.1"})
        self._categories = None

    # ------------------------------------------------------------------ transport
    def _req(self, method, path, **kw):
        """One HTTP call with retries on rate limits (429, CloudFront 403), server errors and network errors."""
        kw.setdefault("timeout", 300)
        for attempt in range(self.retries + 1):
            wait = min(60, 5 * 2 ** attempt)
            try:
                r = self.s.request(method, self.base + path, **kw)
            except requests.RequestException as e:
                if attempt == self.retries:
                    raise PlexError(f"network error: {type(e).__name__}: {e}") from None
            else:
                if r.status_code == 401:
                    raise PlexError("HTTP 401: the API key was rejected. Check PLEX_API_KEY "
                                    "(Plex Search > Profile > API Key).")
                throttled = r.status_code == 403 and "could not be satisfied" in r.text
                if not (throttled or r.status_code in RETRY_STATUSES) or attempt == self.retries:
                    return r
                if r.headers.get("retry-after", "").isdigit():
                    wait = min(300, int(r.headers["retry-after"]))
            time.sleep(wait)

    @staticmethod
    def _check(r):
        if r.status_code >= 400:
            try:
                j = r.json()
                if isinstance(j, dict) and (j.get("data") or {}).get("unknown_ids"):
                    raise PlexError(f"HTTP {r.status_code}: not a recognized Plex ID: {j['data']['unknown_ids']}")
                msg = j.get("error") or j.get("detail") or j if isinstance(j, dict) else j
            except ValueError:
                msg = r.text[:300]
            raise PlexError(f"HTTP {r.status_code}: {msg}")
        return r

    def _json(self, method, path, **kw):
        return self._check(self._req(method, path, **kw)).json()

    # ------------------------------------------------------------------ metadata
    def version(self):
        return self._json("GET", "/version").get("version")

    def categories(self):
        """Valid category names on this host (they differ between production and beta)."""
        if self._categories is None:
            self._categories = sorted(k for k in self._json("GET", "/categories") if not k.startswith("_"))
        return self._categories

    def _validate_categories(self, categories):
        if not categories:
            return None
        bad = [c for c in categories if c not in self.categories()]
        if bad:
            raise PlexError(f"Unknown category {bad}. Valid on {self.base}: {', '.join(self.categories())}")
        return list(categories)

    # ------------------------------------------------------------------ resolve
    def resolve(self, term, category=None, limit=1, organism=None):
        """Candidate matches for one term, best first: [{"term","id","title","category","match_type"}]."""
        params = {"limit": limit}
        if category:
            params["category"] = category
        if organism:
            params["organism"] = organism
        data = self._json("POST", "/suggestions", params=params, json={"terms": [term]}, timeout=60)
        out = []
        for m in data:
            if not m.get("id"):
                continue
            e = m.get("entity") or m
            out.append({"term": term, "id": m["id"], "title": e.get("title"), "category": e.get("category"),
                        "match_type": m.get("match-type")})
        return out[:limit]

    def resolve_terms(self, terms, category=None, organism=None):
        """Best match per term, one request per term (batched requests drop matches): {term: match or None}."""
        terms = list(dict.fromkeys(t.strip() for t in terms if t and t.strip()))
        with ThreadPoolExecutor(self.workers) as pool:
            found = list(pool.map(lambda t: self.resolve(t, category, 1, organism), terms))
        return {t: (m[0] if m else None) for t, m in zip(terms, found)}

    # ------------------------------------------------------------------ search
    def search(self, ids, categories=None, top=10, sim_type=None, sim_threshold=None, find_related=False,
               page_token=None, search_id=None, **extra):
        """
        Ranked results for Plex IDs. Options go in the query string (the body holds only ids/search_id).
        Returns {"results": {category: [item]}, "totals": {...}, "search_id", "page_token"}, filtered to
        `categories` and cut to `top` per category on the client, because the server may ignore limit_categories
        (10.0.x returns every category). Keep the returned search_id for evidence(), network(), connected()
        and export().
        Extra keyword arguments are passed through as query parameters (e.g. xf=..., imap=0, sim_limit=50).
        """
        categories = self._validate_categories(categories)
        params = {"page_size": top}
        if categories:
            params["limit_categories"] = categories
        if sim_type is not None:
            params["sim_type"] = sim_type
        if sim_threshold is not None:
            params["sim_threshold"] = sim_threshold
        if find_related:
            params["find_related"] = "true"
        if page_token:
            params["page_token"] = page_token
        params.update({k: v for k, v in extra.items() if v is not None})
        body = {"search_id": search_id} if search_id else {"ids": list(ids)}

        start = time.time()
        while True:
            r = self._req("POST", "/search", params=params, json=body, timeout=120)
            if r.status_code == 200:
                data = r.json()
                break
            if r.status_code in (201, 202):
                if time.time() - start > self.timeout:
                    raise PlexError(f"search still computing after {self.timeout}s")
                time.sleep(3)
                continue
            self._check(r)
        results = data.get("results") or {}
        if categories:
            results = {c: v for c, v in results.items() if c in categories}
        results = {c: v[:top] for c, v in results.items()}
        return {"results": results, "totals": data.get("totals") or {}, "search_id": data.get("search_id"),
                "page_token": data.get("page_token")}

    # ------------------------------------------------------------------ records
    def entity(self, pid):
        return self._json("GET", f"/entity/{quote(pid, safe=':|/')}", timeout=60)

    def entities(self, ids):
        """Stored records for many IDs, in parallel: {id: record or {"error": "..."}}."""
        def one(pid):
            try:
                return self.entity(pid)
            except PlexError as e:
                return {"error": str(e)}
        ids = list(dict.fromkeys(ids))
        with ThreadPoolExecutor(self.workers) as pool:
            return dict(zip(ids, pool.map(one, ids)))

    def members(self, set_id):
        return self._json("GET", f"/members/{quote(set_id, safe=':|/')}", timeout=60)

    # ------------------------------------------------------------------ result endpoints (take a search_id)
    def _search_id(self, ids, search_id, search_kw):
        """/evidence, /network, /connected and /export take the search_id of a finished search, never raw ids
        (since the 2026-10 API change, PLEX-6260/6261). Run the search first if only ids were given; pass the
        same similarity settings as the search you are following up."""
        if search_id:
            return search_id
        if not ids:
            raise PlexError("give ids or the search_id of an earlier search()")
        sid = self.search(ids, top=1, **search_kw)["search_id"]
        if not sid:
            raise PlexError("the search returned no search_id")
        return sid

    def evidence(self, ids, target_id, limit=3, datasets_filter=None, search_id=None, **search_kw):
        """Evidence paths from the search's query IDs to one result (target_id)."""
        body = {"search_id": self._search_id(ids, search_id, search_kw), "target_id": target_id, "limit": limit}
        if datasets_filter:
            body["datasets_filter"] = datasets_filter
        return self._result_call("/evidence", body).json()

    def network(self, ids, target_category, datasets_filter=None, search_id=None, **search_kw):
        """Network graph from the search's results to one category: {"graph": ...}."""
        body = {"search_id": self._search_id(ids, search_id, search_kw), "target_category": target_category}
        if datasets_filter:
            body["datasets_filter"] = datasets_filter
        return self._result_call("/network", body).json()

    def connected(self, ids, category, datasets_filter=None, search_id=None, **search_kw):
        """IDs in `category` connected to the search's results, optionally only through `datasets_filter`."""
        body = {"search_id": self._search_id(ids, search_id, search_kw), "category": category}
        if datasets_filter:
            body["datasets_filter"] = datasets_filter
        return self._result_call("/connected", body).json().get("ids", [])

    def export(self, ids, path, fmt=None, limit=100, search_id=None, **search_kw):
        """Write the search's results (every category, `limit` rows each) to `path` as CSV, TSV or XLSX.
        For a table of chosen categories, build it from search() instead."""
        fmt = fmt or os.path.splitext(path)[1].lstrip(".").lower() or "csv"
        body = {"search_id": self._search_id(ids, search_id, search_kw), "export_format": fmt, "limit": limit}
        r = self._result_call("/export", body)
        with open(path, "wb") as f:
            f.write(r.content)
        return path

    def _result_call(self, path, body):
        """POST to a result endpoint; it answers 202 while the search behind the search_id is still running."""
        start = time.time()
        while True:
            r = self._req("POST", path, json=body, timeout=600)
            if r.status_code != 202:
                break
            if time.time() - start > self.timeout:
                raise PlexError(f"{path}: search still computing after {self.timeout}s")
            time.sleep(3)
        if r.status_code == 404:
            raise PlexError(f"HTTP 404 from {path}: the search_id is unknown or expired; run search() again")
        return self._check(r)

    # ------------------------------------------------------------------ analyst
    def ask_analyst(self, question, ids=None, sim_type=None, sim_threshold=None, on_progress=None, agent=None,
                    search_id=None, history=None):
        """
        Ask a Plex agent and return its final written answer (text).
          ids or search_id -> the search analyst (MCP search_analyst): answers about that search. sim_type /
                              sim_threshold go in the URL and set the search it analyzes; with search_id, the
                              search keeps the settings it was run with.
          neither          -> the guide agent (MCP guide_agent): resolves names and runs its own searches.
                              sim_type / sim_threshold are written into the question, since it picks its own.
        agent= overrides this (help, guide, search-analyst, coach). The server's own default without ids is
        "help", which never searches and answers from model knowledge, so this client asks for "guide" instead.

        Follow-up questions: the server keeps no memory between calls, so the earlier turns must be sent again.
        Pass the same list as history= on every call (start with []); the earlier turns are sent before the
        new question, and the question and answer are appended to the list. Keep the same search_id (or ids)
        and agent for the whole conversation: the guide cannot see a search_id and disowns answers it did not
        write, so follow-ups about a search go to the search analyst.
        Tries POST /chat, then POST /search on older servers.
        """
        about_search = bool(ids or search_id)
        if agent is None:   # explicit: with only a search_id, the server would pick "help"
            agent = "search-analyst" if about_search else "guide"
        qp = {"stream": "true"}
        if agent:
            qp["agent"] = agent
        if about_search:
            if sim_type is not None:
                qp["sim_type"] = sim_type
            if sim_threshold is not None:
                qp["sim_threshold"] = sim_threshold
        elif sim_type is not None:
            question += f" Use {sim_type or 'no'} similarity"
            question += f" with a threshold of {sim_threshold}." if sim_threshold is not None else "."
        turn = {"role": "user", "content": [{"text": question}]}
        body = {"messages": list(history or []) + [turn]}
        if search_id:
            body["search_id"] = search_id
        elif ids:
            body["ids"] = list(ids)
        for _ in range(24):     # 409: this conversation still has a turn running; wait for it (up to 2 min)
            r = self._req("POST", "/chat", params=qp, json=body, timeout=120)
            if r.status_code != 409:
                break
            time.sleep(5)
        if r.status_code == 404:
            r = self._req("POST", "/search", params=qp, json=body, timeout=120)
        reply = self._check(r).json()
        stream_id = reply.get("stream_id")
        if not stream_id:
            if reply.get("content"):      # "help" agent: direct answer, no stream, no search
                answer = "".join(b.get("text", "") for b in reply["content"])
                self._remember(history, turn, answer)
                return answer
            raise PlexError(f"no stream_id in reply: {r.text[:300]}")
        answer = self._read_answer(stream_id, on_progress)
        self._remember(history, turn, answer)
        return answer

    @staticmethod
    def _remember(history, turn, answer):
        if history is not None:
            history += [turn, {"role": "assistant", "content": [{"text": answer}]}]

    def _read_answer(self, stream_id, on_progress=None):
        """Read an agent turn's SSE stream and return the last assistant message once the turn ends."""

        answer, current, event, start = "", [], None, time.time()
        with self.s.get(f"{self.base}/stream/{stream_id}", headers={"accept": "text/event-stream"},
                        stream=True, timeout=(30, self.timeout)) as s:
            self._check(s)
            for line in s.iter_lines(decode_unicode=True):
                if time.time() - start > self.timeout:
                    raise PlexError(f"analyst still running after {self.timeout}s")
                if not line:
                    continue
                if line.startswith("event:"):
                    event = line[6:].strip()
                    if event == "message_start":
                        current = []
                    continue
                if not line.startswith("data:"):
                    continue
                try:
                    data = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if event == "content_block_delta" and data.get("role", "assistant") == "assistant":
                    current.append((data.get("delta") or {}).get("text") or "")
                elif event == "content_block_start" and on_progress:
                    tool = ((data.get("start") or {}).get("toolUse") or {}).get("name")
                    if tool:
                        on_progress(f"{time.time() - start:.0f}s: analyst calls {tool}")
                elif event == "message_stop" and data.get("role") == "assistant":
                    if "".join(current).strip():
                        answer = "".join(current)
                    if data.get("stopReason") == "end_turn":
                        return answer
                elif event in ("error", "search_error", "interrupt"):
                    raise PlexError(f"analyst stopped ({event}): {data}")
        return answer

    def cancel(self, stream_id):
        """Stop a running agent turn (and its sub-agents) by the stream_id a chat dispatch returned."""
        return self._json("DELETE", f"/stream/{stream_id}", timeout=60)


# ---------------------------------------------------------------------- CLI
def _print_rows(rows, cols):
    """Aligned table; the last column is printed in full (titles can be long)."""
    widths = {c: max([len(c)] + [len(str(r.get(c, "") or "")) for r in rows]) for c in cols[:-1]}
    print("  ".join([c.ljust(widths[c]) for c in cols[:-1]] + [cols[-1]]))
    for r in rows:
        print("  ".join([str(r.get(c, "") or "").ljust(widths[c]) for c in cols[:-1]] +
                        [str(r.get(cols[-1], "") or "")]))


def search_rows(res, query=""):
    """Flatten a search() result into table rows: query, category, rank, id, title, plus the category total."""
    return [{"query": query, "category": cat, "rank": item.get("rank"), "id": item.get("id"),
             "title": (item.get("entity") or {}).get("title"), "category_total": res["totals"].get(cat)}
            for cat, items in res["results"].items() for item in items]


def write_csv(rows, path):
    """Write a list of dicts to CSV (UTF-8 with BOM, so Excel shows non-ASCII names correctly)."""
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {path}", file=sys.stderr)


def _save(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    print(f"Saved JSON to {path}", file=sys.stderr)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description="Plex Search REST API client (see the plex-search:api skill). "
                                 "@FILE in place of values reads them from FILE, one per line.",
                                 fromfile_prefix_chars="@")
    ap.add_argument("--host", default=None, help="prod (default), beta, or a URL")
    ap.add_argument("--json", metavar="FILE", help="also save the full result as JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("resolve", help="names, symbols, SMILES or external IDs -> Plex IDs")
    p.add_argument("terms", nargs="+")
    p.add_argument("--category")
    p.add_argument("--organism", help="targets only, e.g. 'Homo sapiens'")
    p.add_argument("--top", type=int, default=1, help="candidates per term (default 1)")
    p.add_argument("--csv", metavar="FILE", help="also write the matches to a CSV file")

    p = sub.add_parser("search", help="ranked results for Plex IDs (several IDs = one combined search; see --each)")
    p.add_argument("ids", nargs="+")
    p.add_argument("--each", action="store_true", help="search each ID separately instead of one combined search")
    p.add_argument("--categories", nargs="+", help="e.g. target pathway disease moa (default: all)")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--sim-type")
    p.add_argument("--sim-threshold", type=float)
    p.add_argument("--find-related", action="store_true")
    p.add_argument("--csv", metavar="FILE", help="also write all rows to a CSV file (query, category, rank, id, title)")

    p = sub.add_parser("entity", help="stored record(s) for Plex IDs")
    p.add_argument("ids", nargs="+")

    p = sub.add_parser("members", help="member IDs of a set")
    p.add_argument("set_id")

    sub.add_parser("categories", help="valid category names on this host")
    sub.add_parser("version", help="software version of this host")

    p = sub.add_parser("evidence", help="evidence paths from query IDs to one result")
    p.add_argument("ids", nargs="+")
    p.add_argument("--target", required=True, help="Plex ID of the result")
    p.add_argument("--limit", type=int, default=3)
    p.add_argument("--sim-type")
    p.add_argument("--sim-threshold", type=float)

    p = sub.add_parser("export", help="CSV/TSV/XLSX export of search results (all categories)")
    p.add_argument("ids", nargs="+")
    p.add_argument("--out", required=True, help="file ending in .csv, .tsv or .xlsx")
    p.add_argument("--limit", type=int, default=100, help="rows per category")
    p.add_argument("--sim-type")
    p.add_argument("--sim-threshold", type=float)

    p = sub.add_parser("ask", help="ask a Plex agent; prints its written answer")
    p.add_argument("question")
    p.add_argument("--ids", nargs="+", help="Plex IDs the question is about (search analyst); without them, "
                                             "the guide agent answers and runs its own searches")
    p.add_argument("--search-id", help="ask about a search already run (search analyst; keeps its settings)")
    p.add_argument("--agent", choices=["guide", "search-analyst", "help", "coach"],
                   help="override the agent (default: search-analyst with --ids/--search-id, guide without)")
    p.add_argument("--history", metavar="FILE",
                   help="JSON file holding the conversation so far: sent before the question, then updated "
                        "with it and the answer. Reuse it, with the same --search-id, for follow-up questions")
    p.add_argument("--sim-type")
    p.add_argument("--sim-threshold", type=float)

    a = ap.parse_args()
    try:
        plex = Plex(a.host)
        if a.cmd == "resolve":
            rows = []
            for t in dict.fromkeys(a.terms):
                found = plex.resolve(t, a.category, a.top, a.organism)
                rows += found or [{"term": t, "id": None, "title": "(no match)"}]
            _print_rows(rows, ["term", "id", "category", "match_type", "title"])
            result = rows
            if a.csv:
                write_csv(rows, a.csv)
        elif a.cmd == "search":
            groups = [[i] for i in a.ids] if a.each else [a.ids]
            settings = (f"sim_type={a.sim_type if a.sim_type is not None else 'server default'}, "
                        f"sim_threshold={a.sim_threshold if a.sim_threshold is not None else 'server default'}")
            result, table = {}, []
            for g in groups:
                res = plex.search(g, a.categories, a.top, a.sim_type, a.sim_threshold, a.find_related)
                result[" ".join(g)] = res
                table += search_rows(res, " ".join(g))
                print(f"\n=== {' + '.join(g)} ({settings})")
                for cat, items in res["results"].items():
                    print(f"\n{cat}: top {len(items)} of {res['totals'].get(cat)}")
                    _print_rows([{"rank": f"{i['rank']:.3f}", "id": i["id"],
                                  "title": (i.get("entity") or {}).get("title")} for i in items],
                                ["rank", "id", "title"])
            if a.csv:
                write_csv(table, a.csv)
            if not a.each:
                result = result[" ".join(a.ids)]
        elif a.cmd == "entity":
            result = plex.entities(a.ids)
            print(json.dumps(result, indent=1, ensure_ascii=False)[:20000])
        elif a.cmd == "members":
            result = plex.members(a.set_id)
            print(f"{len(result)} members:", ", ".join(result[:200]))
        elif a.cmd == "categories":
            result = plex.categories()
            print("\n".join(result))
        elif a.cmd == "version":
            result = plex.version()
            print(result)
        elif a.cmd == "evidence":
            result = plex.evidence(a.ids, a.target, a.limit, sim_type=a.sim_type, sim_threshold=a.sim_threshold)
            for n, path in enumerate(result.get("paths") or [], 1):
                hops = [(x.get("entity") or {}).get("title") or (x.get("entity") or {}).get("id")
                        for x in path if x.get("type") == "node"]
                print(f"path {n}: " + " -> ".join(str(h) for h in hops))
        elif a.cmd == "export":
            result = plex.export(a.ids, a.out, None, a.limit, sim_type=a.sim_type, sim_threshold=a.sim_threshold)
            print(f"Wrote {result}")
        elif a.cmd == "ask":
            history = None
            if a.history:
                history = []
                if os.path.exists(a.history):
                    with open(a.history, encoding="utf-8") as f:
                        history = json.load(f)
            result = plex.ask_analyst(a.question, a.ids, a.sim_type, a.sim_threshold,
                                      on_progress=lambda m: print(m, file=sys.stderr), agent=a.agent,
                                      search_id=a.search_id, history=history)
            if a.history:
                with open(a.history, "w", encoding="utf-8") as f:
                    json.dump(history, f, indent=1, ensure_ascii=False)
                print(f"Conversation ({len(history) // 2} turns) saved to {a.history}", file=sys.stderr)
            print(result)
        if a.json:
            _save(result, a.json)
    except PlexError as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    main()
