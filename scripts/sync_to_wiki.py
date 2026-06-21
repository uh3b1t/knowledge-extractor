#!/usr/bin/env python3
"""Sync generated specs into an LLM Wiki project and trigger re-ingest.

LLM Wiki's v1 API is read-only except for `sources/rescan` (no upload endpoint),
so this script does the wiring in two steps:
  1. copy specs/*.spec.md into <wiki-project>/raw/sources/
  2. POST /api/v1/projects/<urlencoded-path>/sources/rescan  -> triggers ingest

Usage:
  python scripts/sync_to_wiki.py --wiki-path /path/to/my-wiki-project
  python scripts/sync_to_wiki.py --wiki-path /path/to/my-wiki --token $TOKEN --specs-dir specs

Exit codes: 0 = ok; 1 = nothing to sync or API error.
"""
import argparse
import json
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wiki-path", required=True,
                    help="LLM Wiki project root (filesystem path); also used as the API project id")
    ap.add_argument("--specs-dir", default="specs", help="local specs output dir (default: specs)")
    ap.add_argument("--token", default=os.environ.get("LLM_WIKI_API_TOKEN", ""),
                    help="API token (default: $LLM_WIKI_API_TOKEN)")
    ap.add_argument("--base", default="http://127.0.0.1:19828", help="LLM Wiki API base URL")
    args = ap.parse_args()

    specs = Path(args.specs_dir)
    md_files = sorted(specs.glob("*.spec.md"))
    if not md_files:
        print(f"[warn] no *.spec.md in {specs} — run the extractor first:")
        print("       python -m knowledge_extractor.cli tests/ --out specs/")
        return 1

    dest = Path(args.wiki_path) / "raw" / "sources"
    dest.mkdir(parents=True, exist_ok=True)
    for f in md_files:
        shutil.copy2(f, dest / f.name)
    print(f"[copy] {len(md_files)} spec(s) -> {dest}")

    proj_id = urllib.parse.quote(str(Path(args.wiki_path).resolve()), safe="")
    url = f"{args.base}/api/v1/projects/{proj_id}/sources/rescan"
    req = urllib.request.Request(url, method="POST")
    if args.token:
        req.add_header("Authorization", f"Bearer {args.token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"[rescan] HTTP {e.code}: {e.read().decode('utf-8', 'replace')}")
        if e.code == 401:
            print("       (auth required — pass --token or set LLM_WIKI_API_TOKEN)")
        if e.code == 404:
            print("       (unknown project — is --wiki-path the exact registered project root?)")
        return 1
    except urllib.error.URLError as e:
        print(f"[rescan] connection failed: {e.reason}")
        print(f"       (is LLM Wiki running at {args.base}? Launch the desktop app, then retry)")
        return 1

    changed = data.get("changedTasks") or []
    print(f"[rescan] ok — {len(changed)} file(s) changed, queued for ingest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
