# Canopy

Canopy turns a messy folder of notes into a folder tree you can actually browse. Point it at a folder on your computer — Markdown notes, PDFs, images, or a CSV of saved links — click **Organize with Ember**, and Canopy works out what everything is, what categories make sense for that collection, and how to arrange it. Your files never move. Only the view changes.

Start for free: mock mode runs the whole app with no API key and no cost. A top-bar toggle switches to live Ember when a key is provided.

## Architecture

![Architecture](docs/assets/architecture.png)

![Information flow](docs/assets/information-flow.gif)

## Why Canopy?

- **One tree for everything.** Markdown notes, CSV link lists, PDFs and images land in the same browsable hierarchy — a Kafka paper, a Kafka note and a Kafka whiteboard photo can sit in the same folder.
- **Multimodal, not just text.** PDFs and images aren't second-class attachments: in live mode Ember sees the PDF's pages and the image itself, and returns the same tags, summary and category attributes as it does for Markdown. Posters, papers and handwritten or whiteboard notes are therefore categorized into the same logical folder tree — a photographed whiteboard diagram of Raft consensus files itself next to your written consensus notes, not in a separate media pile.
- **Categories come from your data, not a template.** Canopy discovers organizing axes from your items' attributes, so a recipe collection offers *By diet / By cuisine / By course*, while a CS vault offers *By topic / By level / By type*. Re-organize any time and compare before/after.
- **Local-first and non-destructive.** Everything runs on your machine: a small FastAPI backend plus a local SQLite file. Organizing is a *view*, never a file operation — you can delete a corpus and re-onboard it whenever you like.
- **Safe to try, cheap to run.** A deterministic **mock mode** runs the whole experience at $0.00 with no API key. Flip the in-app toggle to **live** when you're ready: real Ember calls are batched, parallel, budget-capped in code ($9.00), and every run's tokens and cost are recorded. Profiling ~2,100 public notes cost **$0.92 total** (≈ $0.0004 per item).
- **Ember's cost changes what's practical.** At roughly four hundredths of a cent per item, organizing isn't a one-shot event you budget for — it's something you can redo casually and at scale: re-organizing a 440-item corpus by a different axis costs under a cent, and even a 1,000+ note vault organizes for well under a dollar. Large, messy, years-old corpora stop being "too big to bother with" and become a click.

> No bundled demo data, by design. Test by selecting a real folder from the Target Scope dropdown (`AI Ember → Organize with Ember → Target Scope → Local folder…`).

## Start

```sh
source .venv/bin/activate
python run.py
# open http://127.0.0.1:8000
```

Or:

```sh
./run-canopy.sh mock   # or ./run-canopy.sh live  (live requires META_API_KEY)
```

The backend is a FastAPI app that also serves the built frontend — exactly one thing to start. The frontend talks to the backend over `/api/v1/...`. The UI never calls Ember directly.

Mode:

- `EMBER_MODE=mock|live` at startup, or the top-bar toggle at runtime (no restart).
- Live uses only Muse Ember through the Meta Model API (`https://api.meta.ai/v1`, model `muse-ember-1.0`). No other models, no embeddings, no vector search.
- A key typed into the toggle is kept only in server memory — never saved to disk, never logged.
- Starting in live mode with no key fails with a clear message rather than quietly falling back to mock:

```sh
EMBER_MODE=live python run.py
# Canopy cannot start in live mode: no API key found. Set META_API_KEY (or EMBER_API_KEY) ...
```

## Setup

```sh
export UV_CACHE_DIR=/tmp/uv-cache   # if ~/.cache is not writable
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python fastapi "uvicorn[standard]" pytest httpx pydantic pypdf
# frontend
cd frontend
npm install --cache /tmp/npm-cache
npm run build
```

Alternatively create the venv with `python3 -m venv .venv` and `pip install` the same packages. The project expects `.venv` at the root.

## Testing with your own folder

There is no bundled demo data. Start the app, go to **AI Ember → Organize with Ember → Target Scope → Local folder…**, enter the path to a folder of real notes (or a single CSV file), and click Organize.

Judge it the way a user would: do the dropdown categories make sense for that folder, does every item land somewhere sensible, and does re-organizing by another category rearrange the tree?

Good first folders: a recipe collection (expect Diet, Cuisine, Course) and a folder of programming notes (expect Topic, Difficulty, Stack or similar).

## API

Small JSON API under `/api/v1/...`:

- `GET /api/v1/health` — `{status, mode, model}`
- `POST /api/v1/scan {path}` — scan folder/CSV → `{corpus_id, scanned, skipped, items}`
- `GET /api/v1/corpora` — list corpora (persisted in SQLite)
- `POST /api/v1/corpora/{id}/rename {name}` — rename
- `DELETE /api/v1/corpora/{id}` — delete (DB rows only; files untouched)
- `POST /api/v1/organize {corpus_id}` — run Steps 1–4 → `{categories, trees, item_count}`
- `GET /api/v1/corpora/{id}/categories` — Step 2 list (fills the Organize-by dropdown)
- `GET /api/v1/corpora/{id}/tree?category=X` — stored tree + placements for a category (no new model call)
- `POST /api/v1/corpora/{id}/reorganize {category}` — same, via POST
- `GET /api/v1/items?corpus_id=&category=&search=` — items (search matches titles, summaries, tags; no scores)
- `GET /api/v1/items/{id}` / `GET /api/v1/items/{id}/file` — item + secure read-only file (never escapes the corpus folder)
- `GET /api/v1/prompts` / `PUT /api/v1/prompts/{id} {template}` — Step 2–4 templates (seeded from `prompts.md`; DB copy is source of truth)
- `POST /api/v1/mode {mode, api_key}` — switch Mock/Live at runtime

## Tests

```sh
PYTHONPATH=. .venv/bin/python -m pytest backend/tests/test_api_contract.py backend/tests/test_live_client.py -v
```

Tests never touch the network or a real API key — the live client is tested against a fake.

## Layout

```
run.py            # starts everything (FastAPI + built frontend on :8000)
run-canopy.sh     # ./run-canopy.sh [mock|live]
backend/          # FastAPI app, sources, Ember clients, SQLite store
  sources.py      # walk folders, parse CSVs
  store.py        # thread-safe SQLite (single connection + lock)
  ember/client.py # mock + live behind one interface
  ember/runner.py # stored-prompt runner for Steps 2–4
  organizer.py    # Steps 1–4 pipeline
frontend/         # React + TypeScript + Tailwind, built to frontend/dist
data/             # local app data (canopy.db, created at runtime)
docs/             # PRD, prompts, API schema
```

How organizing works (see `PRD.md` + `prompts.md` for the full spec): Step 1 tags/summarizes in batches of ~15 (parallel, 429/5xx backoff 1s/2s/4s, missing-item retry once); Step 2 discovers up to 8 categories from all tags; Step 3 builds one tree per category (≤3 levels, ≤8 per level, each tag to exactly one leaf, exact spelling kept); Step 4 places each document deterministically (deepest match wins, tree order breaks ties, one document one folder per category) with an Ember classifier only for the remainder (verbatim path or Uncategorized, low-confidence → Uncategorized). Re-organizing later costs nothing — it renders the stored tree.
