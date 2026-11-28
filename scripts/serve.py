#!/usr/bin/env python3
"""Serve the SkillsCDA site at one fixed local address (work plan, Phase 0).

Browsers keep saved data, such as coding in browser storage, separately for
each exact address, port included. So the site must always open at:

    http://localhost:8765/

Opening the site's files directly doesn't work: browsers block a page opened
from disk from loading its JSON data.

Only this computer can reach the server (it listens on 127.0.0.1). It serves
one folder, site/ by default, never the whole project, so _raw/, coding/ and
drafts stay out of reach. Stop it with Ctrl+C.

Usage (from the project folder):
    python3 scripts/serve.py
    python3 scripts/serve.py --dir site --no-open
"""
from __future__ import annotations

import argparse
import functools
import http.server
import sys
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765
URL = "http://localhost:%d/" % PORT
PROJECT = Path(__file__).resolve().parent.parent

# A backstop behind each page's own Content-Security-Policy meta tag (work plan
# §0.7): only the site's own files, no plugins, no framing by other pages.
CSP = ("default-src 'self'; script-src 'self'; object-src 'none'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".json": "application/json",
        ".js": "text/javascript",
        ".txt": "text/plain; charset=utf-8",
    }

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # always show the current data
        self.send_header("X-Content-Type-Options", "nosniff")  # text stays text
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404, "No page here")
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="site", help="folder to serve, relative to the project (default: site)")
    ap.add_argument("--no-open", action="store_true", help="don't open a browser tab")
    args = ap.parse_args()

    folder = Path(args.dir)
    folder = (folder if folder.is_absolute() else PROJECT / folder).resolve()
    if not folder.is_dir():
        sys.exit("Nothing to serve yet: %s doesn't exist. The site is built from Phase 3 on." % folder)
    if folder == PROJECT or folder in PROJECT.parents:
        sys.exit("Refusing to serve the whole project: that would expose _raw/, coding/ and drafts. Serve site/ instead.")
    if (folder / "_raw").exists() or (folder / ".git").exists():
        sys.exit("Refusing to serve %s: it holds _raw/ or .git/." % folder)

    handler = functools.partial(Handler, directory=str(folder))
    try:
        server = http.server.ThreadingHTTPServer((HOST, PORT), handler)
    except OSError:
        sys.exit("Port %d is already in use, perhaps by an earlier copy of this script. Close it and try again. "
                 "Don't switch to another port: browser storage is tied to this exact address." % PORT)

    print("Serving %s at %s (this computer only). Stop with Ctrl+C." % (folder, URL), flush=True)
    if not args.no_open:
        webbrowser.open(URL)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
