// SkillsCDA preview page (work plan, Phase P).
// Reads the pointer list in starter-list.js, fetches each skill's text from
// GitHub when it is opened, checks it against the listed git ID, and shows it
// as plain text. Skill text is never saved; only Elissa's notes are.
(function () {
  'use strict';

  const RAW = 'https://raw.githubusercontent.com';
  const GH = 'https://github.com';
  const SHA_RE = /^[0-9a-f]{40}$/;
  const NAME_RE = /^[A-Za-z0-9_.-]{1,100}$/;
  const MAX_BYTES = 300000;
  const NOTES_KEY = 'skills-preview-notes-v1';
  const CODER_KEY = 'skills-preview-coder-v1';

  const $ = (id) => document.getElementById(id);
  const pool = window.PREVIEW_POOL;
  const SET_RE = /^[1-9]\d{0,8}$/;
  // The list shown: drawn from the pool for a set number in the address
  // (?set=12345), or the fixed starter list (?set=starter, or when there's no pool).
  let list = null;

  let entries = [];
  let current = null;
  let loadToken = 0;
  let lastRange = null;
  let pending = null;
  let flashTimer = null;
  let notes = readNotes();

  // ---------- checks: the list is built from GitHub data, so check it again here ----------

  function validName(s) { return typeof s === 'string' && NAME_RE.test(s) && s !== '.' && s !== '..'; }
  function validRepo(r) {
    if (typeof r !== 'string') return false;
    const p = r.split('/');
    return p.length === 2 && p.every(validName);
  }
  function validPath(p) {
    return typeof p === 'string' && p.length > 0 && p.length <= 400 && p[0] !== '/' &&
      !/[\u0000-\u001f\u007f]/.test(p) &&
      p.split('/').every((s) => s !== '' && s !== '.' && s !== '..');
  }
  function validEntry(e) {
    return !!e && typeof e === 'object' && /^s\d{2,3}$/.test(e.id) && validRepo(e.repo) &&
      SHA_RE.test(e.commit) && validPath(e.path) && SHA_RE.test(e.blob);
  }

  const encPath = (p) => p.split('/').map(encodeURIComponent).join('/');
  const rawUrl = (e) => `${RAW}/${e.repo}/${e.commit}/${encPath(e.path)}`;
  const githubUrl = (e) => `${GH}/${e.repo}/blob/${e.commit}/${encPath(e.path)}`;
  const noteKey = (e) => `${e.repo}@${e.commit}:${e.path}`;
  const fmt = (n) => Number(n).toLocaleString('en-US');

  // ---------- display: plain text only (work plan §0.7) ----------

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function renderText(container, text) {
    const lines = text.split(/\r\n|\r|\n/);
    if (lines.length > 1 && lines[lines.length - 1] === '') lines.pop();
    const frag = document.createDocumentFragment();
    lines.forEach((line, i) => {
      const d = el('div', 'line', line);
      d.dataset.n = String(i + 1);
      frag.appendChild(d);
    });
    container.replaceChildren(frag);
    return lines.length;
  }

  function displayName(e) {
    const parts = e.path.split('/');
    return parts.length > 1 ? parts[parts.length - 2] : e.path;
  }

  function setStatus(text, kind) {
    const s = $('s-status');
    s.textContent = text;
    s.className = 'status' + (kind ? ' ' + kind : '');
  }

  function flash(text) {
    const f = $('flash');
    f.textContent = text;
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => { f.textContent = ''; }, 7000);
  }

  // ---------- fetching and checking ----------

  async function gitBlobId(bytes) {
    if (!(window.crypto && crypto.subtle)) return null;
    const head = new TextEncoder().encode('blob ' + bytes.length + '\0');
    const all = new Uint8Array(head.length + bytes.length);
    all.set(head, 0);
    all.set(bytes, head.length);
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-1', all));
    return Array.from(digest, (b) => b.toString(16).padStart(2, '0')).join('');
  }

  async function fetchText(e) {
    const res = await fetch(rawUrl(e), { cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer' });
    if (!res.ok) throw new Error('GitHub answered ' + res.status);
    const declared = Number(res.headers.get('content-length') || 0);
    if (declared > MAX_BYTES) throw new Error('the file is larger than expected');
    const bytes = new Uint8Array(await res.arrayBuffer());
    if (bytes.length > MAX_BYTES) throw new Error('the file is larger than expected');
    return { bytes, text: new TextDecoder('utf-8').decode(bytes), id: await gitBlobId(bytes) };
  }

  // ---------- drawing a set of skills from the pool ----------
  // Same set number + same pool = same skills, in any browser. The draw follows
  // the DRAWS quotas in make_preview_list.py, and skips a skill whose git ID or
  // folder name is already in the set. Set numbers here aren't comparable to
  // make_preview_list.py --seed values (different random number generator).

  function rng(seed) { // mulberry32
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function shuffle(arr, rand) {
    const a = arr.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(rand() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }

  function drawSet(p, seed) {
    const rand = rng(seed);
    const seenBlobs = new Set();
    const seenFolders = new Set();
    const folderOf = (path) => { const s = path.split('/'); return s.length > 1 ? s[s.length - 2].toLowerCase() : ''; };
    const fresh = (s) => !seenBlobs.has(s[2]) && !seenFolders.has(folderOf(s[0]));
    const take = (s) => { seenBlobs.add(s[2]); seenFolders.add(folderOf(s[0])); };
    const sources = Array.isArray(p.sources) ? p.sources : [];
    const out = [];
    const add = (d, src, s) => out.push({
      group: d.group, group_label: d.label, repo: src.repo, commit: src.commit,
      path: s[0], size: s[1], blob: s[2],
      plugin: src.plugin || null, publisher: src.publisher || null,
      listed_in: src.listed_in || null, stored_in: src.stored_in || null,
    });
    const skillsOf = (src) => (src && Array.isArray(src.skills) ? src.skills.filter((s) => Array.isArray(s) && s.length === 3) : []);

    (Array.isArray(p.draws) ? p.draws : []).forEach((d) => {
      const n = Number(d.n) || 0;
      const idx = Array.isArray(d.sources) ? d.sources.filter((i) => sources[i]) : [];
      if (d.mode === 'one-per-source') {
        let got = 0;
        for (const i of shuffle(idx, rand)) {
          if (got >= n) break;
          const options = skillsOf(sources[i]).filter(fresh);
          if (!options.length) continue;
          const s = options[Math.floor(rand() * options.length)];
          take(s);
          add(d, sources[i], s);
          got++;
        }
      } else {
        const all = [];
        idx.forEach((i) => skillsOf(sources[i]).forEach((s) => all.push([i, s])));
        all.sort((x, y) => (x[1][0] < y[1][0] ? -1 : x[1][0] > y[1][0] ? 1 : 0));
        let got = 0;
        for (const [i, s] of shuffle(all, rand)) {
          if (got >= n) break;
          if (!fresh(s)) continue;
          take(s);
          add(d, sources[i], s);
          got++;
        }
      }
    });
    out.forEach((e, i) => { e.id = 's' + String(i + 1).padStart(2, '0'); });
    return out;
  }

  function poolSize(p) {
    return (p.sources || []).reduce((t, s) => t + (Array.isArray(s.skills) ? s.skills.length : 0), 0);
  }

  function newSetNumber() {
    const buf = new Uint32Array(1);
    (window.crypto || {}).getRandomValues ? crypto.getRandomValues(buf) : (buf[0] = Date.now());
    return 1 + (buf[0] % 999999);
  }

  function setAddress(seed) {
    const u = new URL(location.href);
    u.searchParams.set('set', String(seed));
    return u;
  }

  // Decide which list to show from the address.
  function chooseList() {
    const params = new URLSearchParams(location.search);
    const asked = params.get('set');
    const starter = window.PREVIEW_LIST;
    const havePool = !!(pool && pool.format === 'skills-preview-pool' && Array.isArray(pool.sources));
    if (!havePool || asked === 'starter') {
      return starter ? Object.assign({ kind: 'starter' }, starter) : null;
    }
    let seed = SET_RE.test(asked || '') ? Number(asked) : null;
    if (seed === null) {
      seed = newSetNumber();
      try { history.replaceState(null, '', setAddress(seed)); } catch (_) { /* file:// in some browsers */ }
    }
    return {
      kind: 'pool',
      seed,
      as_of: pool.as_of || null,
      generated_at: pool.generated_at,
      script_version: pool.script_version,
      pool_size: poolSize(pool),
      entries: drawSet(pool, seed),
    };
  }

  function newSet() {
    flushPending();
    location.href = setAddress(newSetNumber()).toString().replace(/#.*$/, '');
  }

  // ---------- browser storage: a working copy of notes only ----------

  function readStore(key, fallback) {
    try {
      const v = localStorage.getItem(key);
      return v == null ? fallback : JSON.parse(v);
    } catch (_) {
      return fallback;
    }
  }
  function writeStore(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
      return true;
    } catch (_) {
      return false;
    }
  }
  function readNotes() {
    const n = readStore(NOTES_KEY, {});
    return n && typeof n === 'object' && !Array.isArray(n) ? n : {};
  }

  // ---------- list and skill view ----------

  function buildNav() {
    const nav = $('list');
    nav.replaceChildren();
    let group = null;
    let ul = null;
    entries.forEach((e) => {
      if (e.group !== group) {
        group = e.group;
        nav.appendChild(el('h2', 'nav-group', `${e.group} · ${e.group_label || ''}`));
        ul = el('ul', 'nav-list');
        nav.appendChild(ul);
      }
      const li = el('li');
      const a = el('a', 'nav-item');
      a.href = '#' + e.id;
      a.dataset.id = e.id;
      a.appendChild(el('span', 'nav-name', displayName(e)));
      a.appendChild(el('span', 'nav-repo', e.plugin ? `${e.plugin} · ${e.repo}` : e.repo));
      if (notes[noteKey(e)]) a.classList.add('has-notes');
      if (current && current.id === e.id) a.classList.add('active');
      li.appendChild(a);
      ul.appendChild(li);
    });
  }

  function buildListInfo(dropped) {
    const parts = list.kind === 'pool' ? [
      `${entries.length} skills`,
      `set ${list.seed}, drawn from a pool of ${fmt(list.pool_size)} skills`,
      list.as_of ? `commits as of ${list.as_of}` : 'commits current when the pool was made',
      `pool made ${list.generated_at}`,
      `script ${list.script_version}`,
    ] : [
      `${entries.length} skills`,
      `starter list, seed ${list.seed}`,
      list.as_of ? `commits as of ${list.as_of}` : 'commits current when the list was made',
      `list made ${list.generated_at}`,
      `script ${list.script_version}`,
    ];
    if (dropped) parts.push(`${dropped} malformed entries refused`);
    $('list-info').textContent = parts.join(' · ');
  }

  function fillMeta(e) {
    const dl = $('s-meta');
    dl.replaceChildren();
    const rows = [
      ['Source', e.repo, null],
      ['Commit', e.commit.slice(0, 12), e.commit],
      ['Path', e.path, null],
      ['Size', fmt(e.size) + ' bytes', null],
      ['Git ID', e.blob.slice(0, 12), e.blob],
      ['Stored in', e.stored_in, null],
      ['Plugin', e.plugin, null],
      ['Publisher (as listed)', e.publisher, null],
      ['Listed in', e.listed_in ? String(e.listed_in).replace(/@([0-9a-f]{12})[0-9a-f]+$/, '@$1') : null, e.listed_in],
    ];
    rows.forEach(([label, value, full]) => {
      if (value == null || value === '') return;
      const row = el('div', 'meta-row');
      row.appendChild(el('dt', null, label));
      const dd = el('dd', null, String(value));
      if (full) dd.title = String(full);
      row.appendChild(dd);
      dl.appendChild(row);
    });
  }

  function savedLabel(n) {
    if (!n) return 'Notes stay in this browser until you save a notes file.';
    const t = new Date(n.updated);
    return 'Kept in this browser, last change ' + (isNaN(t) ? n.updated : t.toLocaleString()) + '. Save a notes file to keep them.';
  }

  async function show(e) {
    flushPending();
    current = e;
    lastRange = null;
    const token = ++loadToken;
    document.querySelectorAll('.nav-item').forEach((a) => a.classList.toggle('active', a.dataset.id === e.id));
    $('empty').hidden = true;
    $('skill').hidden = false;
    $('s-group').textContent = `${e.group} · ${e.group_label || ''}`;
    $('s-title').textContent = displayName(e);
    fillMeta(e);
    $('s-github').href = githubUrl(e);
    $('s-raw').href = rawUrl(e);
    $('s-notes').value = (notes[noteKey(e)] || {}).note || '';
    $('s-saved').textContent = savedLabel(notes[noteKey(e)]);
    $('s-text').replaceChildren();
    setStatus('Fetching the text from GitHub…', 'wait');
    window.scrollTo(0, 0);
    try {
      const got = await fetchText(e);
      if (token !== loadToken) return;
      const n = renderText($('s-text'), got.text);
      const size = `Fetched ${fmt(got.bytes.length)} bytes, ${fmt(n)} lines.`;
      if (got.id === null) {
        setStatus(`${size} This browser can't check the git ID.`, 'warn');
      } else if (got.id === e.blob) {
        setStatus(`${size} Matches the listed git ID.`, 'ok');
      } else {
        setStatus(`This text doesn't match the listed git ID (expected ${e.blob.slice(0, 10)}…, got ${got.id.slice(0, 10)}…). Don't code it until it's checked.`, 'bad');
      }
    } catch (err) {
      if (token !== loadToken) return;
      const why = err && err.message ? err.message : 'network error';
      setStatus(`Couldn't fetch the text (${why}). The Raw text link may still work.`, 'bad');
    }
  }

  function showFromHash() {
    const id = decodeURIComponent(location.hash.slice(1));
    const e = entries.find((x) => x.id === id);
    if (e) {
      show(e);
    } else if (!current) {
      $('skill').hidden = true;
      $('empty').hidden = false;
    }
  }

  // ---------- notes ----------

  function storeNote(e, value) {
    const k = noteKey(e);
    if (!value.trim()) {
      delete notes[k];
    } else {
      notes[k] = {
        repo: e.repo, commit: e.commit, path: e.path, blob: e.blob,
        note: value, coder: $('coder').value.trim() || null, updated: new Date().toISOString(),
      };
    }
    const ok = writeStore(NOTES_KEY, notes);
    if (current === e) {
      $('s-saved').textContent = ok ? savedLabel(notes[k]) : "Couldn't keep notes in this browser. Use Save notes file.";
    }
    const a = document.querySelector(`.nav-item[data-id="${e.id}"]`);
    if (a) a.classList.toggle('has-notes', !!notes[k]);
  }

  function flushPending() {
    if (!pending) return;
    clearTimeout(pending.timer);
    const p = pending;
    pending = null;
    storeNote(p.entry, p.value);
  }

  function onNotesInput() {
    if (!current) return;
    if (pending) clearTimeout(pending.timer);
    const entry = current;
    const value = $('s-notes').value;
    pending = { entry, value, timer: setTimeout(flushPending, 400) };
  }

  function saveNotesFile() {
    flushPending();
    const coder = $('coder').value.trim();
    const payload = {
      format: 'skills-preview-notes',
      version: 1,
      coder: coder || null,
      saved_at: new Date().toISOString(),
      list: list ? { kind: list.kind, generated_at: list.generated_at, seed: list.seed, as_of: list.as_of, script_version: list.script_version } : null,
      notes: Object.values(notes),
    };
    const blob = new Blob([JSON.stringify(payload, null, 2) + '\n'], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    const who = (coder || 'coder').replace(/[^A-Za-z0-9_-]+/g, '-').slice(0, 40);
    a.download = `preview-notes_${who}_${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    flash(`Saved ${payload.notes.length} notes to your Downloads folder. Move the file into the project's preview/notes folder.`);
  }

  async function loadNotesFile(ev) {
    const file = ev.target.files && ev.target.files[0];
    ev.target.value = '';
    if (!file) return;
    if (file.size > 5000000) { flash('That file is too large to be a notes file.'); return; }
    let data;
    try {
      data = JSON.parse(await file.text());
    } catch (_) {
      flash("That file isn't valid JSON.");
      return;
    }
    if (!data || data.format !== 'skills-preview-notes' || !Array.isArray(data.notes)) {
      flash("That isn't a preview notes file.");
      return;
    }
    flushPending();
    let added = 0;
    let kept = 0;
    data.notes.forEach((n) => {
      if (!n || !validRepo(n.repo) || !SHA_RE.test(n.commit) || !validPath(n.path) || typeof n.note !== 'string') return;
      const k = `${n.repo}@${n.commit}:${n.path}`;
      const mine = notes[k];
      const theirs = typeof n.updated === 'string' ? n.updated : '';
      if (mine && mine.updated && mine.updated >= theirs) { kept++; return; }
      notes[k] = {
        repo: n.repo, commit: n.commit, path: n.path,
        blob: SHA_RE.test(n.blob) ? n.blob : null,
        note: n.note.slice(0, 200000),
        coder: typeof n.coder === 'string' ? n.coder.slice(0, 40) : null,
        updated: theirs || new Date().toISOString(),
      };
      added++;
    });
    writeStore(NOTES_KEY, notes);
    buildNav();
    if (current) {
      $('s-notes').value = (notes[noteKey(current)] || {}).note || '';
      $('s-saved').textContent = savedLabel(notes[noteKey(current)]);
    }
    flash(`Loaded ${added} notes` + (kept ? `; kept ${kept} newer notes already in this browser.` : '.'));
  }

  // ---------- quoting a selection with its line numbers ----------

  function rememberSelection() {
    const sel = document.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return;
    const r = sel.getRangeAt(0);
    if ($('s-text').contains(r.commonAncestorContainer)) lastRange = r.cloneRange();
  }

  function lineOf(node, offset, isEnd) {
    let n = node;
    if (n && n.nodeType === 1 && !(n.closest && n.closest('.line')) && n.childNodes.length) {
      const i = isEnd ? Math.max(0, offset - 1) : Math.min(offset, n.childNodes.length - 1);
      n = n.childNodes[i];
    }
    const elx = n && (n.nodeType === 1 ? n : n.parentElement);
    const line = elx && elx.closest && elx.closest('.line');
    return line ? Number(line.dataset.n) : null;
  }

  function quoteSelection() {
    if (!current) return;
    const r = lastRange;
    if (!r || r.collapsed || !$('s-text').contains(r.commonAncestorContainer)) {
      flash('Select some text in the skill first.');
      return;
    }
    const text = r.toString().replace(/\s+/g, ' ').trim();
    if (!text) { flash('Select some text in the skill first.'); return; }
    const a = lineOf(r.startContainer, r.startOffset, false);
    const b = lineOf(r.endContainer, r.endOffset, true);
    const ref = a && b ? (a === b ? `L${a}` : `L${a}–${b}`) : 'L?';
    const quote = `${ref}: "${text.length > 1500 ? text.slice(0, 1500) + '…' : text}"\n`;
    const ta = $('s-notes');
    ta.value = ta.value ? ta.value.replace(/\s*$/, '\n\n') + quote : quote;
    if (pending) { clearTimeout(pending.timer); pending = null; }
    storeNote(current, ta.value);
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  }

  // ---------- self-test of the display and checks ----------

  async function selfTest() {
    const sample =
      'First line\n' +
      '<script>window.__previewPwned = true</script>\n' +
      '<img src="x" onerror="window.__previewPwned = true">\n' +
      '<a href="javascript:void(0)">a link</a>\n' +
      '**Markdown** and [links](https://example.com) stay as typed\n' +
      'Emoji 🙂 and accents: café, naïve\n';
    const box = el('div');
    box.hidden = true;
    document.body.appendChild(box);
    renderText(box, sample);
    const enc = new TextEncoder();
    const fake = { repo: 'a/b', commit: 'f'.repeat(40), path: 'x y/SKILL.md' };
    const hex = (i) => i.toString(16).padStart(40, '0');
    const mk = (repo, k, start) => ({ repo, commit: 'a'.repeat(40), skills: Array.from({ length: k }, (_, j) => [`s/${repo.replace('/', '-')}-${j}/SKILL.md`, 100, hex(start + j)]) });
    const testPool = {
      sources: [mk('a/one', 30, 1), mk('b/two', 30, 100), mk('c/x', 3, 200), mk('c/y', 3, 300), mk('c/z', 3, 400), mk('c/w', 3, 500)],
      draws: [
        { group: 'A', label: 'A', n: 3, mode: 'pool', sources: [0] },
        { group: 'B', label: 'B', n: 4, mode: 'pool', sources: [1] },
        { group: 'C', label: 'C', n: 3, mode: 'one-per-source', sources: [2, 3, 4, 5] },
      ],
    };
    const sig = (set) => set.map((e) => e.blob).join(',');
    const d1 = drawSet(testPool, 4242);
    const d2 = drawSet(testPool, 4242);
    const d3 = drawSet(testPool, 4243);
    const cRepos = d1.filter((e) => e.group === 'C').map((e) => e.repo);
    const checks = [
      ['Skill text creates no page elements (no scripts, images or links)', box.querySelectorAll('*:not(.line)').length === 0],
      ['Skill text is shown exactly as written', Array.from(box.children, (d) => d.textContent).join('\n') + '\n' === sample],
      ['Nothing in the test text ran', window.__previewPwned !== true],
      ['Git ID check gives the known value for "hello world"', (await gitBlobId(enc.encode('hello world\n'))) === '3b18e512dba79e4c8300dd08aeb37f8e728b8dad'],
      ['Git ID check gives the known value for an empty file', (await gitBlobId(new Uint8Array(0))) === 'e69de29bb2d1d6434b8b29ae775ad8c2e48c5391'],
      ['Unsafe paths are refused', !validPath('../x') && !validPath('/etc/x') && !validPath('a//b') && !validPath('a/\u0000b') && validPath('skills/pdf/SKILL.md')],
      ['Text links point only at GitHub’s raw file server', rawUrl(fake) === `${RAW}/a/b/${'f'.repeat(40)}/x%20y/SKILL.md`],
      ['A set has 10 skills in the planned mix (3 A, 4 B, 3 C)', d1.length === 10 && d1.filter((e) => e.group === 'A').length === 3 && d1.filter((e) => e.group === 'B').length === 4],
      ['The same set number always gives the same skills', sig(d1) === sig(d2)],
      ['A different set number gives a different set', sig(d1) !== sig(d3)],
      ['No skill appears twice; third-party skills come from different plugins', new Set(d1.map((e) => e.blob)).size === d1.length && new Set(cRepos).size === cRepos.length],
    ];
    box.remove();
    const failed = checks.filter((c) => !c[1]).length;
    const out = $('selftest-result');
    out.replaceChildren();
    out.appendChild(el('span', failed ? 'bad' : 'ok',
      failed ? `Self-test: ${failed} of ${checks.length} checks failed.` : `Self-test: all ${checks.length} checks passed.`));
    const ul = el('ul', 'checks');
    checks.forEach(([name, ok]) => ul.appendChild(el('li', ok ? 'ok' : 'bad', (ok ? '✓ ' : '✗ ') + name)));
    out.appendChild(ul);
  }

  // ---------- start ----------

  function init() {
    $('coder').value = readStore(CODER_KEY, '') || '';
    $('coder').addEventListener('input', () => writeStore(CODER_KEY, $('coder').value.trim()));
    $('save-notes').addEventListener('click', saveNotesFile);
    $('load-notes-btn').addEventListener('click', () => $('load-notes').click());
    $('load-notes').addEventListener('change', loadNotesFile);
    $('quote').addEventListener('click', quoteSelection);
    $('s-notes').addEventListener('input', onNotesInput);
    $('selftest').addEventListener('click', selfTest);
    document.addEventListener('selectionchange', rememberSelection);
    window.addEventListener('hashchange', showFromHash);
    window.addEventListener('beforeunload', flushPending);

    list = chooseList();
    if (list && list.kind === 'pool') {
      $('set-box').hidden = false;
      $('set-label').textContent = `Set ${list.seed}`;
      $('set-label').title = 'Bookmark or share this page address to open the same 10 skills again.';
      $('new-set').addEventListener('click', newSet);
    }
    if (!list || !Array.isArray(list.entries)) {
      $('empty').textContent = 'No list found. Run python3 scripts/make_preview_pool.py (or make_preview_list.py) from the project folder, then reload this page.';
      return;
    }
    entries = list.entries.filter(validEntry);
    buildNav();
    buildListInfo(list.entries.length - entries.length);
    showFromHash();
  }

  init();
})();
