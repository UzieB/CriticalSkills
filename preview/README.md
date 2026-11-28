# Preview page

An informal reader for early code development (work plan, Phase P). It is not the formal sample.

## Use it

1. Open `index.html` by double-clicking it (or open the live site, below).
2. Each time the page opens it draws a new set of 10 skills and shows its number (for example **Set 48213**) at the top. The number is also in the page address (`index.html?set=48213`). Bookmark or share that address to open the same 10 again.
3. Press **New set of 10** for a different set.
4. Pick a skill on the left. The page fetches its text from GitHub, checks it against the listed git ID, and shows it as plain text with line numbers.
5. Write notes on the right. Select text and press **Quote selection** to add it with its line numbers.
6. Press **Save notes file** now and then. The file lands in Downloads; move it into `preview/notes/`. The file records which set you were reading.

Notes are kept in the browser as a working copy, matched by repo, commit and path, so they follow a skill across sets. Browser storage can be cleared, so the saved file is the real record.

To open the original fixed starter set, add `?set=starter` to the address.

## Where the 10 come from

`skill-pool.js` lists every skill the preview can draw from, at a pinned commit per repo. The page draws 10 from it in the same mix as before (3 Anthropic, 2 OpenAI, 2 OpenAI plugins, 3 third-party plugins listed by Anthropic, one skill per plugin), never the same skill twice in a set. The same set number and the same pool always give the same 10.

Make or refresh the pool from the project folder:

```bash
python3 scripts/make_preview_pool.py
python3 scripts/make_preview_pool.py --as-of 2026-10-01
```

Without a GitHub token the script lists a sample of 30 third-party plugins, because GitHub allows only 60 unsigned requests an hour. With `GITHUB_TOKEN` set it lists all of them. The mix per source is set in `DRAWS` in `scripts/make_preview_list.py`.

A new pool changes which sets the numbers give, so record the pool date (shown at the bottom of the page) with any set you use.

If there's no `skill-pool.js`, the page shows the starter list as before. `scripts/make_preview_list.py --seed 7` still makes a fixed starter list.

## Live site on GitHub

`.github/workflows/preview-site.yml` publishes the page on GitHub Pages and rebuilds the pool every Monday, on each push to `main`, and when run by hand.

1. Put the project's `preview/`, `scripts/` and `.github/` folders in a GitHub repo. Leave out drafts, data and notes you don't want public. The workflow publishes only the page files, never `preview/notes/`, but everything in a public repo can be seen.
2. In the repo, go to Settings > Pages and set Source to "GitHub Actions".
3. Push, or run the workflow from the Actions tab. The site address appears in the workflow run.

Each visitor gets a new set of 10 on each visit. Browser notes on the live site are separate from notes on your computer; use the notes files to move between them.

## What is and isn't stored

- `skill-pool.js` and `starter-list.js` hold pointers only: repo, commit, path, size and git ID. No skill text.
- Skill text is fetched each time a skill is opened, with browser caching off, and is gone when the tab closes.
- The page can connect to GitHub's raw file server only, and only to fetch text. Drawing a set happens inside the page and needs no connection.
- **Run display self-test**, at the bottom of the page, checks that HTML or script tags in skill text show as plain characters and never run, and that set numbers give the same set every time.
