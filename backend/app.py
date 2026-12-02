"""FastAPI app for Canopy."""
from __future__ import annotations
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.store import Store, default_db_path
from backend.sources import scan_path
from backend.seeding import seed_prompts
from backend.ember.client import MockEmberClient, LiveEmberClient, META_MODEL
from backend import organizer as org

_STORE: Store | None = None
_STORE_LOCK = threading.Lock()

def get_store() -> Store:
    global _STORE
    if _STORE is None:
        with _STORE_LOCK:
            if _STORE is None:
                _STORE = Store()
                try:
                    seed_prompts(_STORE)
                except Exception:
                    pass
    return _STORE

def _env_key() -> str | None:
    for k in ("META_API_KEY", "EMBER_API_KEY", "META_EMBER_API_KEY"):
        v = os.environ.get(k)
        if v and v.strip():
            return v.strip()
    return None

_STATE = {
    "mode": None,
    "api_key": None,  # memory only, never persisted
    "lock": threading.Lock(),
    "progress": {},  # corpus_id -> dict
}

def _init_state():
    if _STATE["mode"] is None:
        m = (os.environ.get("EMBER_MODE") or "mock").strip().lower()
        if m not in ("mock", "live"):
            m = "mock"
        _STATE["mode"] = m
        _STATE["api_key"] = _env_key() if m == "live" else None

def current_mode() -> str:
    _init_state()
    with _STATE["lock"]:
        return _STATE["mode"]

def current_key() -> str | None:
    _init_state()
    with _STATE["lock"]:
        return _STATE["api_key"] or _env_key()

def set_mode(mode: str, api_key: str | None = None):
    _init_state()
    with _STATE["lock"]:
        _STATE["mode"] = mode
        if api_key is not None:
            _STATE["api_key"] = api_key
        elif mode == "mock":
            # keep key in memory for later live switch? PRD: key kept only in memory, never saved.
            # Keep existing key for convenience, but mock doesn't need it.
            pass

class ScanRequest(BaseModel):
    path: str

class OrganizeRequest(BaseModel):
    corpus_id: str

class RenameRequest(BaseModel):
    name: str

class ModeRequest(BaseModel):
    mode: str = "mock"
    api_key: str | None = None
    key: str | None = None  # alias

class PromptUpdate(BaseModel):
    template: str

def create_app() -> FastAPI:
    _init_state()
    app = FastAPI(title="Canopy", version="0.1.0")
    mock_client = MockEmberClient()

    def _progress_cb(corpus_id: str):
        def cb(step: str, percent: int, done: int, total: int):
            _STATE["progress"][corpus_id] = {"step": step, "percent": percent, "done": done, "total": total, "ts": time.time()}
        return cb

    # ---- health ----
    @app.get("/api/v1/health")
    @app.get("/health")
    def health():
        return {"status": "ok", "mode": current_mode(), "model": META_MODEL}
    # ---- mode ----
    @app.get("/api/v1/mode")
    def get_mode():
        return {"mode": current_mode(), "has_key": bool(current_key())}
    @app.post("/api/v1/mode")
    def post_mode(req: ModeRequest):
        mode = (req.mode or "").strip().lower()
        if mode not in ("mock", "live"):
            raise HTTPException(status_code=400, detail="mode must be mock or live")
        key = req.api_key or req.key
        if mode == "live":
            if not key:
                key = _env_key() or current_key()
            if not key:
                raise HTTPException(status_code=400, detail="Live mode requires an API key. Provide META_API_KEY in the environment or pass api_key to /api/v1/mode. Starting in live mode without a key is not allowed because it would silently fall back to mock.")
        set_mode(mode, key)
        return {"mode": current_mode(), "has_key": bool(current_key())}
    # ---- filesystem picker ----
    @app.get("/api/v1/fs/list")
    def fs_list(path: str | None = Query(default=None)):
        base = Path(path) if path else Path.home()
        try:
            base = base.resolve()
        except Exception:
            raise HTTPException(status_code=400, detail=f"Invalid path: {path}")
        if not base.exists():
            raise HTTPException(status_code=404, detail=f"Path not found: {base}")
        if base.is_file():
            base = base.parent
        entries = []
        try:
            kids = sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
        for k in kids:
            if k.name.startswith("."):
                continue
            if k.is_dir():
                entries.append({"name": k.name, "path": str(k), "is_dir": True})
            elif k.suffix.lower() == ".csv":
                entries.append({"name": k.name, "path": str(k), "is_dir": False})
        parent = str(base.parent) if base.parent != base else None
        return {"path": str(base), "parent": parent, "entries": entries}
    @app.get("/api/v1/fs/home")
    def fs_home():
        return {"home": str(Path.home())}
    # ---- scan ----
    @app.post("/api/v1/scan")
    @app.post("/scan")
    def scan(req: ScanRequest):
        store = get_store()
        p = Path(req.path)
        if not p.exists():
            raise HTTPException(status_code=404, detail=f"Path not found: {req.path}")
        try:
            name, source_type, items, skipped = scan_path(p)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
        corpus = store.create_corpus(name=name, source_path=str(p), source_type=source_type)
        stored = store.add_items(corpus["id"], items)
        return {
            "corpus_id": corpus["id"],
            "corpus": corpus,
            "scanned": len(stored),
            "skipped": skipped,
            "items": stored,
        }
    # ---- corpora ----
    @app.get("/api/v1/corpora")
    @app.get("/corpora")
    def list_corpora():
        store = get_store()
        corpora = store.list_corpora()
        return {"corpora": corpora, "count": len(corpora)}
    @app.get("/api/v1/corpora/{corpus_id}")
    def get_corpus(corpus_id: str):
        store = get_store()
        c = store.get_corpus(corpus_id)
        if not c:
            raise HTTPException(status_code=404, detail="Corpus not found")
        # include categories if organized
        cats = store.get_categories(corpus_id)
        return {"corpus": c, "categories": cats}
    @app.post("/api/v1/corpora/{corpus_id}/rename")
    @app.put("/api/v1/corpora/{corpus_id}/rename")
    @app.patch("/api/v1/corpora/{corpus_id}/rename")
    def rename_corpus(corpus_id: str, req: RenameRequest):
        store = get_store()
        updated = store.rename_corpus(corpus_id, req.name)
        if not updated:
            raise HTTPException(status_code=404, detail="Corpus not found")
        return {"corpus": updated}
    @app.patch("/api/v1/corpora/{corpus_id}")
    def patch_corpus(corpus_id: str, req: RenameRequest):
        return rename_corpus(corpus_id, req)
    @app.delete("/api/v1/corpora/{corpus_id}")
    @app.delete("/corpora/{corpus_id}")
    def delete_corpus(corpus_id: str):
        store = get_store()
        ok = store.delete_corpus(corpus_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Corpus not found")
        return {"deleted": True, "corpus_id": corpus_id}
    @app.get("/api/v1/corpora/{corpus_id}/categories")
    def get_categories(corpus_id: str):
        store = get_store()
        if not store.get_corpus(corpus_id):
            raise HTTPException(status_code=404, detail="Corpus not found")
        cats = store.get_categories(corpus_id)
        return {"corpus_id": corpus_id, "categories": cats, "count": len(cats)}
    @app.get("/api/v1/corpora/{corpus_id}/tree")
    def get_tree(corpus_id: str, category: str = Query(default=None)):
        store = get_store()
        if not store.get_corpus(corpus_id):
            raise HTTPException(status_code=404, detail="Corpus not found")
        if category is None:
            trees = store.list_trees(corpus_id)
            return {"corpus_id": corpus_id, "trees": trees}
        tree = store.get_tree(corpus_id, category)
        if tree is None:
            raise HTTPException(status_code=404, detail=f"Tree not found for category {category}")
        placements = store.get_placements(corpus_id, category)
        return {"corpus_id": corpus_id, "category": category, "tree": tree, "placements": placements}
    @app.post("/api/v1/corpora/{corpus_id}/reorganize")
    def reorganize(corpus_id: str, body: dict | None = None):
        # re-organize = render stored tree for chosen category, no new model call
        store = get_store()
        if not store.get_corpus(corpus_id):
            raise HTTPException(status_code=404, detail="Corpus not found")
        cats = store.get_categories(corpus_id)
        if not cats:
            raise HTTPException(status_code=400, detail="Corpus has not been organized yet")
        cat_name = (body or {}).get("category") if body else None
        if not cat_name:
            cat_name = cats[0]["name"]
        tree = store.get_tree(corpus_id, cat_name)
        if tree is None:
            raise HTTPException(status_code=404, detail=f"Tree not found for category {cat_name}")
        placements = store.get_placements(corpus_id, cat_name)
        return {"corpus_id": corpus_id, "category": cat_name, "tree": tree, "placements": placements, "categories": cats}
    # ---- organize ----
    @app.post("/api/v1/organize")
    @app.post("/organize")
    def organize(req: OrganizeRequest):
        store = get_store()
        if not store.get_corpus(req.corpus_id):
            raise HTTPException(status_code=404, detail="Corpus not found")
        mode = current_mode()
        key = current_key()
        live_client = None
        if mode == "live":
            if not key:
                raise HTTPException(status_code=400, detail="Live mode requires an API key. Set META_API_KEY or pass api_key via /api/v1/mode.")
            live_client = LiveEmberClient(api_key=key)
        try:
            result = org.organize_corpus(store, req.corpus_id, mode, mock_client, live_client, progress_cb=_progress_cb(req.corpus_id))
        except Exception as e:
            # surface backend's actual error message
            raise HTTPException(status_code=500, detail=str(e))
        return result
    @app.get("/api/v1/organize/progress/{corpus_id}")
    @app.get("/api/v1/progress/{corpus_id}")
    def get_progress(corpus_id: str):
        p = _STATE["progress"].get(corpus_id)
        return p or {"step": "idle", "percent": 0, "done": 0, "total": 0}
    # ---- items ----
    @app.get("/api/v1/items")
    @app.get("/items")
    def list_items(corpus_id: str | None = None, category: str | None = None, search: str | None = None, q: str | None = None):
        store = get_store()
        term = search or q
        items = store.list_items(corpus_id=corpus_id, category=category)
        if term:
            low = term.lower()
            filtered = []
            for it in items:
                hay = ((it.get("title") or "") + " " + (it.get("summary") or "") + " " + " ".join(it.get("tags") or [])).lower()
                if low in hay:
                    filtered.append(it)
            items = filtered
        return {"items": items, "count": len(items), "corpus_id": corpus_id, "category": category}
    @app.get("/api/v1/items/{item_id}")
    def get_item(item_id: str):
        store = get_store()
        it = store.get_item(item_id)
        if not it:
            raise HTTPException(status_code=404, detail="Item not found")
        return it
    @app.get("/api/v1/items/{item_id}/file")
    def get_item_file(item_id: str):
        store = get_store()
        it = store.get_item(item_id)
        if not it:
            raise HTTPException(status_code=404, detail="Item not found")
        fp = it.get("file_path")
        if not fp:
            raise HTTPException(status_code=404, detail="This item has no local file")
        corpus = store.get_corpus(it["corpus_id"])
        if not corpus:
            raise HTTPException(status_code=404, detail="Corpus not found")
        # security: file must be inside corpus source_path
        corpus_root = Path(corpus["source_path"]).resolve()
        target = Path(fp).resolve()
        try:
            target.relative_to(corpus_root)
        except ValueError:
            raise HTTPException(status_code=403, detail="File is outside the corpus folder")
        if not target.exists():
            raise HTTPException(status_code=404, detail="File not found on disk")
        media = {
            ".pdf": "application/pdf",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
            ".md": "text/markdown; charset=utf-8",
        }.get(target.suffix.lower(), "application/octet-stream")
        return FileResponse(str(target), media_type=media, filename=target.name)
    # ---- prompts ----
    @app.get("/api/v1/prompts")
    def list_prompts():
        store = get_store()
        try:
            seed_prompts(store)
        except Exception:
            pass
        return {"prompts": store.list_prompts()}
    @app.get("/api/v1/prompts/{prompt_id}")
    def get_prompt(prompt_id: str):
        store = get_store()
        t = store.get_prompt(prompt_id)
        if t is None:
            raise HTTPException(status_code=404, detail="Prompt not found")
        return {"id": prompt_id, "template": t}
    @app.put("/api/v1/prompts/{prompt_id}")
    @app.post("/api/v1/prompts/{prompt_id}")
    def update_prompt(prompt_id: str, req: PromptUpdate):
        if prompt_id not in ("2a", "2b", "2c"):
            raise HTTPException(status_code=400, detail="prompt_id must be 2a, 2b, or 2c")
        store = get_store()
        store.set_prompt(prompt_id, req.template)
        return {"id": prompt_id, "template": req.template}
    # ---- static frontend ----
    root = Path(__file__).resolve().parent.parent
    dist = root / "frontend" / "dist"
    if dist.exists():
        # serve index at / and static assets
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="frontend")
    else:
        @app.get("/")
        def root_index():
            return JSONResponse({"app": "Canopy", "status": "API ready", "frontend": "not built", "health": "/api/v1/health"})
    return app

app = create_app()
