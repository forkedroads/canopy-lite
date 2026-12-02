# Canopy — Product Requirements

Canopy turns a messy folder of notes into a folder tree you can
actually browse.

You point it at a folder on your own computer — Markdown notes, PDFs,
images, or a CSV of saved links — click **Organize with Ember**, and
Canopy works out what everything is, what categories make sense for
that collection, and how to arrange it. Your files never move. Only
the view changes.

This document is the plan for building it. It is intentionally plain.
If something is not mentioned, keep it simple and leave it out.

**One hard rule:** the app's AI features may only use Muse Ember
through the Meta Model API (`https://api.meta.ai/v1`, model
`muse-ember-1.0`). No other models, no embeddings, no vector search.

**Required companion file:** `prompts.md` sits next to this
document and is part of the spec, not an appendix. It contains the
exact Ember prompts for Steps 2–4 (category discovery, taxonomy
building, document classification). Read it before building those
steps, copy its prompts word for word into the app, and if the two
files ever disagree about a prompt, `prompts.md` wins.

---

## What the user can do

1. **Organize a folder.** Choose a folder (or one CSV file), click
   Organize, and get a tree on the left with item cards in the middle.
2. **Browse by different categories.** After organizing, a dropdown
   offers the categories discovered for that collection — Diet,
   Cuisine, Course, Topic, whatever the data supports. Choosing one
   redraws the tree for that category.
3. **Read things in place.** Markdown opens in a reader, PDFs and
   images open in a simple viewer, and web bookmarks open in the
   browser. Minimize (or Esc) returns to the cards.
4. **Keep several collections.** Every folder you organize becomes a
   "corpus" that stays in the app after restarts. You can switch
   between corpora, rename one, or delete one and add it again later.
5. **Start for free.** A built-in mock mode runs the whole app with
   no API key and no cost. A toggle in the top bar switches to the
   real Ember API when a key is provided.

## What goes in

A selected folder may contain any mix of:

- Markdown notes (`.md`), walked recursively. Hidden folders
  (`.obsidian`, `.trash`, anything starting with `.`) are skipped.
- CSV files, chosen directly or found inside the folder. The usual
  shape is a Raindrop export (`title,url,excerpt,created,tags`), but
  a plain list of URLs, one per line, should also work. Rows with no
  title and no URL are skipped, not fatal.
- PDFs (`.pdf`) and images (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`).
  Anything else is ignored and counted as skipped.

For every item, Canopy stores the title, a text excerpt, the link if
it has one, the date, a one-sentence summary, a handful of **tags**,
and which corpus it belongs to. Tags are the raw material for
everything that follows, so they matter most: 3–5 lowercase keywords
per item that a person would actually use to file it.

For PDFs, the stored text is extracted locally. For images, there is
no local text — in live mode Ember sees the image itself; in mock
mode it gets filename-based tags and is otherwise left uncategorized.

## How organizing works

Organizing is four steps. The first reads documents; the next three
turn tags into a tree. The exact wording for steps 2–4 lives in
`prompts.md` (the companion file above) — that file is
the prompt spec. Tweak the prompts there first, then make the code
match.

### Step 1 — Tag and summarize (Pass 1)

Each item is sent to Ember with its title and the first ~2,000
characters of text. Bookmarks also send their URL and any tags they
already have. Images are sent as images; PDFs as their first 10
pages. Files over the size limits (20 MB for a PDF, 10 MB for an
image) are not sent at all — they still appear in the tree, just
without content-based tags.

Ember replies, per item, with tags, a one-sentence summary, and a few
simple attributes (topic, type, difficulty, and — for recipes — diet,
cuisine, course, main ingredient; for code notes, stack and
language). If something cannot be told from the item, the value is
`unknown`. Never guess.

Text items go in batches of about 15 per call, and batches run in
parallel. If Ember replies with throttling errors (HTTP 429 or 5xx),
wait and retry with backoff (1s, 2s, 4s) rather than giving up. If a
batch reply leaves an item out, ask once more for just that item.

### Step 2 — Discover the categories (Prompt 2a)

Ember looks at *all the tags in the corpus together* and works out
what categories they fall into — up to 8, with simple one- or
two-word names, grouped by the kind of thing a tag describes
(origin, format, topic, method, and so on). Generic tags that appear
everywhere ("recipe", "document") and placeholders ("unknown") are
ignored, and spelling variants count as the same concept.

The output is just a list: category name, a one-sentence description,
and a few example tags. **This list is what fills the "Organize by"
dropdown.** Nothing about it is hardcoded — a recipe collection
produces Diet, Cuisine, Course; a code collection produces entirely
different categories.

### Step 3 — Build each category's tree (Prompt 2b)

For one category at a time, Ember takes that category's tags (with
their document counts) and arranges them into a small hierarchy: at
most 3 levels (Category → Sub-category → Nested Sub-category), at
most 8 folders at any level, nesting only where a group is genuinely
broad enough to split.

Two rules keep the tree honest:

- Every selected tag goes to **exactly one** leaf. Tags are never
  repeated across branches.
- Folder names stay simple (1–2 words), and tags keep their exact
  original spelling so they can be matched back to documents.

The reply is JSON: branch nodes with `children`, leaf nodes with a
slash-delimited `path` and their `tags`.

### Step 4 — Place the documents (deterministic mapping + Prompt 2c)

Most documents place themselves: if one of a document's tags appears
in the category's tree, the document belongs at that leaf. When a
document has tags in several leaves of the same category, it goes to
**one** of them — the deepest match wins, and tree order breaks
ties. One document, one folder, per category. No exceptions.

Documents whose tags place them nowhere are sent to Ember in batches
(Prompt 2c) with the list of allowed leaf paths. Ember must pick a
path verbatim from that list, or `"Uncategorized"` — it may not
invent new paths. Every document gets an answer, with a confidence
(`high`, `medium`, or `low`); low-confidence guesses that nothing
corroborates are treated as Uncategorized.

Re-organizing after this costs nothing and calls nothing: every
category's tree was already built in Step 3, so choosing a category
from the dropdown simply renders the stored tree for it.

## The screens

One window, three areas, in a dark, calm, Finder-like style (deep
navy surfaces, indigo/lavender accent, Inter font, JetBrains Mono for
counts and paths).

- **Top bar:** the Canopy logo and name, a search box in the middle
  (titles, summaries and tags; ⌘K focuses it; matches are
  highlighted), and the Mock/Live toggle on the right.
- **Left sidebar:** the folder tree. Every corpus is a top-level
  folder with the selected category's folders nested under it and a
  count on the right. Each corpus has a rename (pencil) and delete
  (trash) action. At the bottom, an "AI Ember" section: *Organize
  with Ember*, *Re-organize / Prompts*, and a note that original
  files are untouched.
- **Main area, three views:**
  - *Library:* a "Re-organize Tree" bar whose dropdown is the Step 2
    category list; item cards in a grid (kind badge — .md Note, PDF,
    Image, Bookmark — a word count, file size or domain, title, short
    summary, tag chips, and where the item sits in the tree);
    All / Notes / Bookmarks filter chips; and, after a re-organize, a
    dismissible before/after comparison.
  - *Organize:* just a "Target Scope" bar — a scope dropdown (your
    sources, or "Local folder…") with a **Browse Folder… button that
    opens the native OS folder dialog** (a typed path is only a
    fallback), and one Organize button. While organizing,
    a progress card shows real progress only (percent, items done,
    current step), never a fake timer.
  - *Reader:* one item, expanded. Markdown renders as formatted text
    (links to other notes open those notes; web links open in the
    browser), PDFs show in the built-in viewer, images show inline.
    Minimize or Esc returns to the grid.
- **Empty and error states matter.** Before anything is organized:
  "N items waiting to be organized — Notes and bookmarks, one tree.
  Nothing moves." If organizing fails, say so plainly, show the
  backend's actual error message, and offer a retry. Empty search
  results should suggest a broader term.

## Click Actions

Action -> Result 

- Click "Organize with Ember" -> Centre shows the Target Scope bar + Organize button; sidebar unchanged. 
- Click "Organize" -> Progress card, then library view: the new corpus's tree is selected in the left pane and its cards are loaded in the centre. 
- Click a corpus / folder (left pane) -> That corpus's folders expand on the left and its items render as cards on the right. 
- Click a note / PDF / image card -> The reader or media viewer replaces the grid. 
- Click Minimize (or press Esc) -> Back to the card grid, same corpus, same folder. 
- Choose a category + "Re-organize" -> The left tree and the cards are replaced by that category's tree, in the same page, with no reload. 

After every action that changes data (scan, organize, re-organize,
rename, delete), the UI re-reads corpora, tree and items from the
server before rendering. The server response is the only source of
truth; never render from stale local state.

## Keeping data

Everything lives in one SQLite database on the user's machine:

- the items and their tags,
- the prompts (from
  `prompts.md` on first run — after that, the database
  copy is the source of truth, so a prompt can be improved without
  redeploying code),
- the discovered categories and the built tree for each category,
- and which corpus each item belongs to.

It all survives restarts. Deleting a corpus removes only its database
rows; files on disk are never touched. Files themselves are not
copied into the database — PDFs and images are served read-only from
the folder they live in, looked up by item ID, and a request must
never be able to reach a file outside that folder.

The backend is a FastAPI app that also serves the built frontend, so
there is exactly one thing to start: `python run.py`, then open
http://127.0.0.1:8000. The frontend talks to the backend over a small
JSON API (`/api/v1/...`: scan, organize, the category list, the tree
for a chosen category, items, corpora). The UI never calls Ember
directly.

Mode switching: `EMBER_MODE=mock|live` at startup, or the top-bar
toggle at runtime. A key typed into the toggle is kept only in the
server's memory — never saved to disk, never logged. Starting in live
mode with no key should fail with a clear message rather than quietly
falling back to mock.

**Mock mode** does the same four steps deterministically, with no
network: tags from titles and frequent words, summaries from the
first real sentence (never YAML frontmatter), categories and trees
built by simple rules over those tags. It spends nothing and must
support the full app on its own — it is how you test offline.

## Technical shape (keep it this simple)

```
canopy/
  run.py            # starts everything
  run-canopy.sh     # ./run-canopy.sh [mock|live]
  backend/          # FastAPI app, sources, Ember clients, SQLite store
  frontend/         # React + TypeScript + Tailwind, built to frontend/dist
  data/             # local app data (SQLite database, created at runtime)
  docs/             # this PRD, prompts.md, API schema, scale results
```

Backend pieces, one responsibility each: a sources module (walk
folders, parse CSVs), an Ember module (mock client and live client
behind one interface, plus the stored-prompt runner for Steps 2–4),
a store module (thread-safe SQLite access — the web framework runs
endpoints in parallel, so guard the single connection with a lock),
and the API itself. The whole thing should stay small enough to hold
in your head: a few thousand lines, not tens of thousands.

## Milestones

Four milestones, built in order, in one continuous run. The builder
verifies each milestone itself using the "Self-checks" listed under
it: run every check, fix any failure, and re-run until it passes —
do not stop to ask for approval between milestones. Stop only if
this document is unclear or contradictory, or if you need something
only the user can provide (such as an API key for a real live call;
in that case finish everything else and report it as deferred). Keep
the app startable and the tests green between milestones, and end
with a final report listing each self-check, the command run, and
its result.

### Milestone 1 — Startable skeleton, launcher, and scanning

Build: the repository layout, the FastAPI app, the SQLite store,
folder/CSV scanning, and the API shell (scan, items, corpora list).
Also deliver `run-canopy.sh`: one command that creates `.venv`,
installs dependencies, and starts the app in mock mode from a clean
checkout. Python 3.11+ and Node/npm (frontend build) are the only
prerequisites.
**Done when:** the server starts with no API key in mock mode, and
scanning a folder from the API returns its items with counts —
including skipped files — without crashing on a bad CSV row.
*Self-checks (run them yourself):* start the server; `GET
/api/v1/health` reports mock mode; create a two-note folder with a
CSV containing one good row and one empty row, `POST /scan` it, and
assert 3 items scanned and 1 skipped; `GET /items` lists them.

### Milestone 2 — Organizing end to end (mock)

Build: Step 1 tag-and-summarize in mock mode, then Steps 2–4 —
category discovery, one tree per category, document placement
(deterministic first, classifier for the remainder) — with prompts
seeded into SQLite from `prompts.md`, plus the automated
tests.
**Done when:** organizing in mock mode puts every item in a tree
exactly once per category (≤ 8 folders per level, ≤ 3 levels, no
empty folders), the discovered categories are produced by the
prompts rather than hardcoded, and the test suite passes with no
network and no key.
*Self-checks:* run the full test suite; then organize a test folder
through the API and programmatically assert every item appears
exactly once per category tree, no folder is empty, the depth and
width limits hold, and the category list in the response came from
the Step 2 prompt output (not a constant in code).

### Milestone 3 — Live Ember

Build: the live Ember client behind the same interface as the mock,
the Mock/Live mode toggle, batched and parallel Pass 1 calls, and
throttling retries. Live tests run against a fake client only.
**Done when:** with a key, the app organizes a real folder using
live Ember calls; without a key, live startup fails with a clear
message; and switching modes in the UI needs no restart.
*Self-checks:* run the live-client tests against the fake client
(batched calls, throttling retry, list-value normalization);
attempt live startup with no key in the environment and assert it
fails with the clear error; if a real key is available in the
environment, organize one small folder live and assert the items
come back tagged — otherwise record this one check as deferred,
not failed.

### Milestone 4 — UI, corpora, and handover

Build: the full React UI (library, organize, and reader views;
sidebar with persistent corpora, rename and delete), FastAPI serving
the built frontend, and a README so someone else can run it. No
bundled demo data: verification is done by selecting a real folder
from the Target Scope dropdown in the UI (see "Testing with your
own folder" below).
**Done when:** the complete user flow works in a browser — onboard a
folder, organize, browse and read items, re-organize by another
category with the tree updating immediately, rename and delete a
corpus, restart, and find every corpus still there.
*Self-checks:* build the frontend (`npm run build`) with no errors;
then script the five clicks from "What happens when you click" in a
real browser (open organize pane → organize → tree + cards visible
→ open a note → minimize back to the grid) and screenshot each view;
start the full app and assert `/` serves the UI and the health,
scan, organize, re-organize, rename and delete endpoints all answer
through the API in sequence (onboard → organize → re-organize →
rename → delete → re-onboard); restart the server process and assert
the corpora are still listed. The final in-browser judgement (do the
categories feel right?) is the user's, after handover.

## How we'll know it works

- Starts with no key in mock mode; organizing a folder chosen
  from the Target Scope dropdown puts every item in the tree
  exactly once per category, in at most 8 folders per level and at
  most 3 levels deep, with no empty folders.
- The category dropdown is filled from Step 2's output — nothing in
  it was hardcoded — and choosing a category redraws the left-hand
  tree immediately, with no new model call.
- A bad CSV row is skipped and counted, never a crash.
- Searching finds only matching items; there are no relevance scores
  anywhere.
- A folder mixing Markdown, a PDF, an image and a CSV produces one
  organized collection; the PDF and image open in the viewer and
  minimize back to the grid.
- Two organized folders can sit side by side after a restart;
  deleting one removes exactly its data, and it can be added again.
- Editing a prompt in the database changes the next organize run's
  categories or trees without touching code.
- The automated tests (`pytest backend/tests/test_api_contract.py`)
  pass, and the frontend builds (`npm run build`). Tests never touch
  the network or a real API key — the live client is tested against a
  fake.

