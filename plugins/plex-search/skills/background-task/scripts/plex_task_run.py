#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["fastmcp>=2.14,<3"]
# ///
"""
Run guide_agent / search_analyst to completion without asking an LLM to poll.

guide_agent and search_analyst always return a task stub immediately; the normal
client-side pattern is to call task_result(task_id=...) every 30-60s until it stops
saying "working". In practice an LLM driving that loop forgets to keep polling, or
gives up after a couple of tries -- especially once a query runs past a few minutes.

This script does the submit+poll loop as plain code instead, so it doesn't depend
on model behavior at all. Invoke it via Bash with run_in_background=true so the
calling turn isn't blocked on it either -- the harness notifies on completion
independent of how long the underlying Plex query takes.

Usage:
  uv run plex_task_run.py --tool search_analyst \
      --args '{"query": "Analyze bioactivity profile of aspirin", "ids": ["unichem:161671"]}'

  # Resume polling a task_id from a previous (e.g. timed-out or interrupted) run:
  uv run plex_task_run.py --resume-task-id <taskId>

Auth / target resolution:
  --url                 full MCP URL, takes precedence over --cell
  --cell                cell name -> https://<cell>.plexsearch.com/mcp
                        ("prod" or omitted -> https://plexsearch.com/mcp)
  --api-key             takes precedence over PLEX_API_KEY env var
"""
import argparse
import asyncio
import json
import os
import sys
import time

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport


def build_url(args: argparse.Namespace) -> str:
    if args.url:
        return args.url
    cell = args.cell or os.environ.get("PLEX_MCP_CELL")
    if not cell or cell == "prod":
        return "https://plexsearch.com/mcp"
    return f"https://{cell}.plexsearch.com/mcp"


def build_headers(args: argparse.Namespace) -> dict:
    api_key = args.api_key or os.environ.get("PLEX_API_KEY")
    if not api_key:
        sys.exit("No API key: pass --api-key or set PLEX_API_KEY")
    return {"x-api-key": api_key}


def extract_payload(result) -> dict:
    """Tool results here are always a plain string (JSON stub, or the final report
    text once a task completes) -- never rely on .data/.structured_content shape."""
    text = None
    if getattr(result, "data", None) is not None:
        text = result.data if isinstance(result.data, str) else json.dumps(result.data)
    elif getattr(result, "structured_content", None):
        sc = result.structured_content
        text = sc.get("result") if "result" in sc else json.dumps(sc)
    elif getattr(result, "content", None):
        text = result.content[0].text
    if text is None:
        return {"status": "completed", "result": str(result)}
    try:
        payload = json.loads(text)
        if not isinstance(payload, dict):
            return {"status": "completed", "result": text}
        return payload
    except (json.JSONDecodeError, TypeError):
        return {"status": "completed", "result": text}


async def poll_until_done(client, task_id: str, poll_interval: float, max_wait: float) -> dict:
    deadline = time.monotonic() + max_wait
    while True:
        await asyncio.sleep(poll_interval)
        try:
            result = await client.call_tool("task_result", {"task_id": task_id})
        except Exception as e:  # noqa: BLE001 - surface as a normal failure payload
            return {"status": "failed", "taskId": task_id, "error": str(e)}
        payload = extract_payload(result)
        if payload.get("status") != "working":
            return payload
        if time.monotonic() > deadline:
            return {
                "status": "timeout",
                "taskId": task_id,
                "message": (
                    f"Still working after {max_wait:.0f}s. Re-run with "
                    f"--resume-task-id {task_id} to keep waiting."
                ),
            }


async def run(args: argparse.Namespace) -> dict:
    transport = StreamableHttpTransport(url=build_url(args), headers=build_headers(args))
    async with Client(transport, timeout=120) as client:
        if args.resume_task_id:
            return await poll_until_done(client, args.resume_task_id, args.poll_interval, args.max_wait)

        tool_args = json.loads(args.args)
        submit = await client.call_tool(args.tool, tool_args)
        payload = extract_payload(submit)
        task_id = payload.get("taskId")
        if not task_id:
            return payload  # already a direct (non-task) result
        return await poll_until_done(client, task_id, args.poll_interval, args.max_wait)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tool", choices=["guide_agent", "search_analyst"], help="Tool to submit")
    p.add_argument("--args", help="JSON object of tool arguments (required unless --resume-task-id)")
    p.add_argument("--resume-task-id", help="Skip submission, just poll an existing taskId")
    p.add_argument("--cell")
    p.add_argument("--url")
    p.add_argument("--api-key")
    p.add_argument("--poll-interval", type=float, default=30, help="Seconds between polls (default 30)")
    p.add_argument(
        "--max-wait",
        type=float,
        default=None,
        help=(
            "Give up after N seconds. Default depends on --tool: search_analyst "
            "typically finishes in 1-2 minutes so defaults to 3600 (1h); guide_agent "
            "can run for hours so defaults to 14400 (4h). Resuming via "
            "--resume-task-id with no --tool defaults to 14400 since the original "
            "tool is unknown."
        ),
    )
    args = p.parse_args()

    if not args.resume_task_id and (not args.tool or not args.args):
        p.error("--tool and --args are required unless --resume-task-id is given")

    if args.max_wait is None:
        args.max_wait = 3600 if args.tool == "search_analyst" else 14400

    result = asyncio.run(run(args))
    print(json.dumps(result, indent=2))
    if result.get("status") == "failed":
        sys.exit(1)


if __name__ == "__main__":
    main()
