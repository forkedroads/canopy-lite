# Canopy API schema (short)

All JSON, under `/api/v1/...`. Frontend never calls Ember directly.

- `GET /api/v1/health` → `{status, mode, model}` (aliases `GET /health`)
- `POST /api/v1/scan {path}` → `{corpus_id, corpus, scanned, skipped, items}` (alias `POST /scan`)
- `GET /api/v1/corpora` → `{corpora, count}` (alias `GET /corpora`)
- `GET /api/v1/corpora/{id}` → `{corpus, categories}`
- `POST /api/v1/corpora/{id}/rename {name}` → `{corpus}`
- `DELETE /api/v1/corpora/{id}` → `{deleted}`
- `POST /api/v1/organize {corpus_id}` → `{corpus_id, categories, trees, item_count}` (alias `POST /organize`)
- `GET /api/v1/corpora/{id}/categories` → `{categories}`
- `GET /api/v1/corpora/{id}/tree?category=X` → `{tree, placements}`
- `POST /api/v1/corpora/{id}/reorganize {category}` → `{tree, placements, categories}`
- `GET /api/v1/items?corpus_id=&category=&search=` → `{items, count}` (alias `GET /items`)
- `GET /api/v1/items/{id}` → item
- `GET /api/v1/items/{id}/file` → file stream (secure: must stay inside corpus folder)
- `GET /api/v1/prompts`, `GET /PUT /api/v1/prompts/{id}` → stored templates
- `GET/POST /api/v1/mode` → switch Mock/Live (key in memory only)
- `GET /api/v1/organize/progress/{corpus_id}` → `{step, percent, done, total}` (real progress only)
