#!/usr/bin/env python3
"""Make the list for the SkillsCDA preview page (work plan, Phase P).

The list holds pointers only: repo, commit, path, size and git blob ID for
each skill. This script never downloads skill text. The preview page fetches
each text from GitHub when Elissa opens it, and never saves it.

Usage (from the project folder):
    python3 scripts/make_preview_list.py
    python3 scripts/make_preview_list.py --seed 7 --as-of 2026-10-01

Network: read-only GET requests to api.github.com and raw.githubusercontent.com.
GitHub allows 60 API requests an hour without signing in; one run uses about
10 to 25. Setting GITHUB_TOKEN in the environment raises the limit (optional).

Output: preview/starter-list.js, a small script file the page loads, so the
page can be opened by double-clicking. The script prints counts, paths and
IDs only, never collected text (work plan §0.4).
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
import urllib.parse
import urllib.request
from pathlib import Path

SCRIPT_VERSION = "0.1"
# Generic on purpose: no project or personal details go to outside services.
USER_AGENT = "preview-list-script/0.1"

# What to draw. Groups follow work plan §4.1. The openai/plugins draw is
# labelled B/D because its publishers haven't been checked yet.
DRAWS = [
    {"group": "A", "label": "Anthropic's own",
     "repo": "anthropics/skills", "prefix": "", "n": 2},
    {"group": "A", "label": "Anthropic's own",
     "repo": "anthropics/claude-plugins-official", "prefix": "plugins/", "n": 1},
    {"group": "B", "label": "OpenAI's own",
     "repo": "openai/skills", "prefix": "", "n": 2},
    {"group": "B/D", "label": "OpenAI plugins repo (publisher not yet checked)",
     "repo": "openai/plugins", "prefix": "plugins/", "n": 2},
    {"group": "C", "label": "Third-party, listed by Anthropic",
     "marketplace": "anthropics/claude-plugins-official", "n": 3},
]
MARKETPLACE_PATH = ".claude-plugin/marketplace.json"
MAX_PARTNER_TRIES = 12
MAX_SKILL_BYTES = 300_000

ALLOWED_PREFIXES = ("https://api.github.com/", "https://raw.githubusercontent.com/")
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
GITHUB_URL_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100}?)(?:\.git)?/?$"
)

api_calls = 0
api_remaining = "?"


# ---------- validation: everything from a repo or marketplace is untrusted ----------

def valid_name(s: object) -> bool:
    return isinstance(s, str) and bool(NAME_RE.match(s)) and s not in (".", "..")


def valid_repo(s: object) -> bool:
    if not isinstance(s, str) or s.count("/") != 1:
        return False
    owner, name = s.split("/")
    return valid_name(owner) and valid_name(name)


def valid_path(p: object) -> bool:
    return (
        isinstance(p, str)
        and 0 < len(p) <= 400
        and not p.startswith("/")
        and not any(ord(c) < 32 or ord(c) == 127 for c in p)
        and all(seg not in ("", ".", "..") for seg in p.split("/"))
    )


def clean_label(s: object, limit: int = 100) -> str | None:
    """Short metadata label (plugin or publisher name): no control characters, capped."""
    if not isinstance(s, str):
        return None
    s = "".join(c for c in s if ord(c) >= 32 and ord(c) != 127).strip()
    return s[:limit] or None


# ---------- network ----------

def get(url: str, api: bool = False) -> bytes:
    global api_calls, api_remaining
    if not url.startswith(ALLOWED_PREFIXES):
        raise ValueError("refusing to fetch an unexpected host")
    headers = {"User-Agent": USER_AGENT}
    if api:
        headers["Accept"] = "application/vnd.github+json"
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            if api:
                api_calls += 1
                api_remaining = r.headers.get("X-RateLimit-Remaining", "?")
            return body
    except urllib.error.HTTPError as e:
        if api:
            api_calls += 1
            api_remaining = e.headers.get("X-RateLimit-Remaining", "?")
            if e.code in (403, 429) and api_remaining == "0":
                sys.exit("GitHub's hourly limit for unsigned requests is used up. Try again in an hour.")
        raise


def api_json(path: str, query: dict | None = None):
    url = "https://api.github.com/" + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    return json.loads(get(url, api=True))


def resolve_commit(repo: str, as_of: str | None) -> tuple[str, str]:
    """Latest commit on the default branch (before as_of, if given)."""
    query = {"per_page": "1"}
    if as_of:
        query["until"] = as_of + "T00:00:00Z"
    data = api_json("repos/%s/commits" % repo, query)
    if not data:
        raise RuntimeError("no commits found")
    sha = data[0]["sha"]
    date = data[0]["commit"]["committer"]["date"]
    if not SHA_RE.match(sha):
        raise RuntimeError("unexpected commit ID")
    return sha, date


_tree_cache: dict = {}


def list_skills(repo: str, sha: str, prefix: str):
    """SKILL.md files under prefix at a commit: paths, sizes, blob IDs. No contents."""
    key = (repo, sha)
    if key not in _tree_cache:
        data = api_json("repos/%s/git/trees/%s" % (repo, sha), {"recursive": "1"})
        _tree_cache[key] = data
    data = _tree_cache[key]
    if data.get("truncated"):
        return None  # repo too large to list in one request; skipped
    found = []
    for t in data.get("tree", []):
        path = t.get("path")
        if t.get("type") != "blob" or not valid_path(path):
            continue
        if path.rsplit("/", 1)[-1].lower() != "skill.md":
            continue
        if prefix and not path.startswith(prefix):
            continue
        size = t.get("size")
        blob = t.get("sha")
        if not isinstance(size, int) or size > MAX_SKILL_BYTES or not SHA_RE.match(str(blob)):
            continue
        found.append({"path": path, "size": size, "blob": blob})
    found.sort(key=lambda f: f["path"])
    return found


# ---------- draws ----------

def entry(draw: dict, repo: str, commit: str, skill: dict, **extra) -> dict:
    e = {
        "group": draw["group"],
        "group_label": draw["label"],
        "repo": repo,
        "commit": commit,
        "path": skill["path"],
        "size": skill["size"],
        "blob": skill["blob"],
        "plugin": None,
        "publisher": None,
        "listed_in": None,
        "stored_in": "vendor repo",
    }
    e.update(extra)
    return e


def marketplace_candidates(market_repo: str, market_sha: str):
    raw = get("https://raw.githubusercontent.com/%s/%s/%s" % (market_repo, market_sha, MARKETPLACE_PATH))
    data = json.loads(raw)  # parsed as data only
    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list):
        raise RuntimeError("marketplace file has no plugin list")
    cands, skipped = [], {}

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    for p in plugins:
        if not isinstance(p, dict):
            skip("malformed entry")
            continue
        name = clean_label(p.get("name"))
        author = p.get("author")
        publisher = clean_label(author.get("name")) if isinstance(author, dict) else None
        src = p.get("source")
        if isinstance(src, str):
            rel = src[2:] if src.startswith("./") else src
            if rel.startswith("external_plugins/") and valid_path(rel):
                cands.append({"name": name, "publisher": publisher, "repo": market_repo,
                              "sha": market_sha, "root": rel, "stored_in": "vendored copy"})
            else:
                skip("Anthropic's own plugin (group A)")
            continue
        if not isinstance(src, dict):
            skip("malformed entry")
            continue
        kind = src.get("source")
        if kind not in ("url", "git-subdir"):
            skip("source type '%s'" % clean_label(kind, 30))
            continue
        m = GITHUB_URL_RE.match(str(src.get("url", "")))
        sha = src.get("sha")
        if not m or not isinstance(sha, str) or not SHA_RE.match(sha):
            skip("not a pinned GitHub commit")
            continue
        repo = "%s/%s" % (m.group(1), m.group(2))
        if not valid_repo(repo):
            skip("unusual repo name")
            continue
        root = ""
        if kind == "git-subdir":
            root = src.get("path")
            if not valid_path(root):
                skip("unusual subfolder path")
                continue
        cands.append({"name": name, "publisher": publisher, "repo": repo, "sha": sha,
                      "root": root, "stored_in": "partner repo"})
    cands.sort(key=lambda c: ((c["name"] or ""), c["repo"], c["root"]))
    return cands, skipped


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261122, help="random seed (recorded in the list)")
    ap.add_argument("--as-of", help="use each repo's last commit before this date (YYYY-MM-DD, UTC); "
                                    "approximate, see work plan Phase P")
    ap.add_argument("--out", default="preview/starter-list.js")
    args = ap.parse_args()
    if args.as_of and not re.match(r"^\d{4}-\d{2}-\d{2}$", args.as_of):
        sys.exit("--as-of must look like 2026-10-01")

    rng = random.Random(args.seed)
    commits, entries, notes = {}, [], []
    seen_blobs = set()
    # Families aren't computed yet (Phase 2), so as a rough stand-in the draw
    # skips a skill whose folder name is already in the set (e.g. the same
    # skill kept in two folders of one repo).
    seen_folders = set()

    def folder(skill):
        parts = skill["path"].split("/")
        return parts[-2].lower() if len(parts) > 1 else ""

    def fresh(skills):
        return [s for s in skills if s["blob"] not in seen_blobs and folder(s) not in seen_folders]

    def take(skill):
        seen_blobs.add(skill["blob"])
        seen_folders.add(folder(skill))

    def commit_for(repo):
        if repo not in commits:
            commits[repo] = resolve_commit(repo, args.as_of)
        return commits[repo][0]

    for draw in DRAWS:
        n = draw["n"]
        if "repo" in draw:
            repo = draw["repo"]
            sha = commit_for(repo)
            pool = fresh(list_skills(repo, sha, draw["prefix"]) or [])
            order = pool[:]
            rng.shuffle(order)
            picked = []
            for s in order:
                if len(picked) >= n:
                    break
                if folder(s) in seen_folders:
                    continue
                take(s)
                picked.append(s)
                entries.append(entry(draw, repo, sha, s))
            print("%-4s %-40s pool %4d  picked %d" % (draw["group"], repo + "/" + draw["prefix"], len(pool), len(picked)))
            continue

        market_repo = draw["marketplace"]
        market_sha = commit_for(market_repo)
        cands, skipped = marketplace_candidates(market_repo, market_sha)
        rng.shuffle(cands)
        got, tries, no_skills, too_big = 0, 0, 0, 0
        for c in cands:
            if got >= n or tries >= MAX_PARTNER_TRIES:
                break
            tries += 1
            try:
                skills = list_skills(c["repo"], c["sha"], c["root"] + "/" if c["root"] else "")
            except urllib.error.HTTPError:
                skills = []
                notes.append("could not list %s at %s" % (c["repo"], c["sha"][:7]))
            if skills is None:
                too_big += 1
                continue
            skills = fresh(skills)
            if not skills:
                no_skills += 1
                continue
            s = rng.choice(skills)
            take(s)
            entries.append(entry(draw, c["repo"], c["sha"], s, plugin=c["name"], publisher=c["publisher"],
                                 listed_in="%s@%s" % (market_repo, market_sha), stored_in=c["stored_in"]))
            got += 1
        print("%-4s %-40s candidates %d  tried %d  picked %d  (no skills %d, too large to list %d)"
              % (draw["group"], market_repo + " marketplace", len(cands), tries, got, no_skills, too_big))
        for reason, count in sorted(skipped.items()):
            print("       skipped %3d: %s" % (count, reason))

    for i, e in enumerate(entries, 1):
        e["id"] = "s%02d" % i

    out = {
        "format": "skills-preview-list",
        "version": 1,
        "script_version": SCRIPT_VERSION,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": args.seed,
        "as_of": args.as_of,
        "commits": {repo: {"commit": sha, "committed": date} for repo, (sha, date) in sorted(commits.items())},
        "notes": notes,
        "entries": entries,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    js = ("// Generated by scripts/make_preview_list.py. Pointers only: no skill text.\n"
          "window.PREVIEW_LIST = " + json.dumps(out, indent=1, ensure_ascii=True) + ";\n")
    out_path.write_text(js, encoding="utf-8")
    print("wrote %d entries to %s (seed %d, as of %s); GitHub API calls %d, remaining this hour %s"
          % (len(entries), out_path, args.seed, args.as_of or "now", api_calls, api_remaining))


if __name__ == "__main__":
    main()
