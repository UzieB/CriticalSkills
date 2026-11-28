#!/usr/bin/env python3
"""Make the skill pool for the SkillsCDA preview page (work plan, Phase P).

make_preview_list.py draws one fixed set of 10. This script instead lists
every SKILL.md the preview draws from, at a pinned commit per repo, and writes
them all to preview/skill-pool.js. The page then draws a different 10 from
that pool each time it is opened, using a seed shown in the page address, so
any set can be opened again later.

The pool holds pointers only: repo, commit, path, size and git blob ID. Like
make_preview_list.py, this script never downloads skill text.

Usage (from the project folder):
    python3 scripts/make_preview_pool.py
    python3 scripts/make_preview_pool.py --as-of 2026-10-01
    GITHUB_TOKEN=... python3 scripts/make_preview_pool.py

Network: read-only GET requests to api.github.com and raw.githubusercontent.com.
Listing every third-party plugin repo takes one request each, so a full pool
needs GITHUB_TOKEN (GitHub allows 60 unsigned requests an hour). Without a
token the script lists a seeded sample of third-party repos (--max-partners,
default 30). The GitHub Action in .github/workflows/preview-site.yml sets the
token automatically.

The draw sizes per source come from DRAWS in make_preview_list.py, so the two
scripts stay in step.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import re
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_preview_list as base  # noqa: E402  (shared checks, network and DRAWS)

POOL_VERSION = "0.1"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--as-of", help="use each repo's last commit before this date (YYYY-MM-DD, UTC); approximate")
    ap.add_argument("--max-partners", type=int, default=None,
                    help="list at most this many third-party repos (default: all with GITHUB_TOKEN, else 30)")
    ap.add_argument("--seed", type=int, default=20261125,
                    help="seed for choosing third-party repos when --max-partners limits them")
    ap.add_argument("--out", default="preview/skill-pool.js")
    args = ap.parse_args()
    if args.as_of and not re.match(r"^\d{4}-\d{2}-\d{2}$", args.as_of):
        sys.exit("--as-of must look like 2026-10-01")
    max_partners = args.max_partners
    if max_partners is None:
        max_partners = 100000 if os.environ.get("GITHUB_TOKEN") else 30

    commits, sources, draws, notes = {}, [], [], []

    def commit_for(repo):
        if repo not in commits:
            commits[repo] = base.resolve_commit(repo, args.as_of)
        return commits[repo][0]

    def compact(skills):
        return [[s["path"], s["size"], s["blob"]] for s in skills]

    for d in base.DRAWS:
        if "repo" in d:
            repo = d["repo"]
            sha = commit_for(repo)
            skills = base.list_skills(repo, sha, d["prefix"])
            if skills is None:
                notes.append("%s was too large to list in one request; left out" % repo)
                skills = []
            sources.append({"repo": repo, "commit": sha, "plugin": None, "publisher": None,
                            "listed_in": None, "stored_in": "vendor repo", "skills": compact(skills)})
            draws.append({"group": d["group"], "label": d["label"], "n": d["n"], "mode": "pool",
                          "sources": [len(sources) - 1]})
            print("%-4s %-40s skills %4d" % (d["group"], repo + "/" + d["prefix"], len(skills)))
            continue

        market_repo = d["marketplace"]
        market_sha = commit_for(market_repo)
        cands, skipped = base.marketplace_candidates(market_repo, market_sha)
        if len(cands) > max_partners:
            random.Random(args.seed).shuffle(cands)
            notes.append("listed %d of %d third-party plugins (seed %d); set GITHUB_TOKEN to list all"
                         % (max_partners, len(cands), args.seed))
            cands = sorted(cands[:max_partners], key=lambda c: ((c["name"] or ""), c["repo"], c["root"]))
        idx, empty, too_big, failed = [], 0, 0, 0
        for c in cands:
            try:
                skills = base.list_skills(c["repo"], c["sha"], c["root"] + "/" if c["root"] else "")
            except urllib.error.HTTPError:
                failed += 1
                notes.append("could not list %s at %s" % (c["repo"], c["sha"][:7]))
                continue
            if skills is None:
                too_big += 1
                continue
            if not skills:
                empty += 1
                continue
            sources.append({"repo": c["repo"], "commit": c["sha"], "plugin": c["name"],
                            "publisher": c["publisher"],
                            "listed_in": "%s@%s" % (market_repo, market_sha),
                            "stored_in": c["stored_in"], "skills": compact(skills)})
            idx.append(len(sources) - 1)
        draws.append({"group": d["group"], "label": d["label"], "n": d["n"],
                      "mode": "one-per-source", "sources": idx})
        print("%-4s %-40s plugins %d  with skills %d  (none %d, too large %d, failed %d)"
              % (d["group"], market_repo + " marketplace", len(cands), len(idx), empty, too_big, failed))
        for reason, count in sorted(skipped.items()):
            print("       skipped %3d: %s" % (count, reason))

    total = sum(len(s["skills"]) for s in sources)
    out = {
        "format": "skills-preview-pool",
        "version": 1,
        "script_version": POOL_VERSION,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": args.as_of,
        "commits": {repo: {"commit": sha, "committed": date} for repo, (sha, date) in sorted(commits.items())},
        "notes": notes,
        "draws": draws,
        "sources": sources,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    js = ("// Generated by scripts/make_preview_pool.py. Pointers only: no skill text.\n"
          "window.PREVIEW_POOL = " + json.dumps(out, separators=(",", ":"), ensure_ascii=True) + ";\n")
    out_path.write_text(js, encoding="utf-8")
    print("wrote %d skills from %d sources to %s (as of %s); GitHub API calls %d, remaining this hour %s"
          % (total, len(sources), out_path, args.as_of or "now", base.api_calls, base.api_remaining))


if __name__ == "__main__":
    main()
