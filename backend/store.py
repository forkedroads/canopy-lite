"""Thread-safe SQLite store for Canopy."""
from __future__ import annotations
import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

def default_db_path() -> Path:
    env = os.environ.get("CANOPY_DB_PATH")
    if env:
        return Path(env)
    root = Path(__file__).resolve().parent.parent
    return root / "data" / "canopy.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS corpora (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  source_path TEXT NOT NULL,
  source_type TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  corpus_id TEXT NOT NULL REFERENCES corpora(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  excerpt TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '',
  url TEXT,
  date TEXT,
  summary TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]',
  attributes TEXT NOT NULL DEFAULT '{}',
  file_path TEXT,
  file_size INTEGER,
  word_count INTEGER DEFAULT 0,
  domain TEXT,
  source_file TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_corpus ON items(corpus_id);
CREATE TABLE IF NOT EXISTS prompts (
  id TEXT PRIMARY KEY,
  template TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS categories (
  id TEXT PRIMARY KEY,
  corpus_id TEXT NOT NULL REFERENCES corpora(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  example_tags TEXT NOT NULL DEFAULT '[]',
  UNIQUE(corpus_id, name)
);
CREATE INDEX IF NOT EXISTS idx_categories_corpus ON categories(corpus_id);
CREATE TABLE IF NOT EXISTS trees (
  corpus_id TEXT NOT NULL REFERENCES corpora(id) ON DELETE CASCADE,
  category TEXT NOT NULL,
  tree_json TEXT NOT NULL,
  PRIMARY KEY (corpus_id, category)
);
CREATE TABLE IF NOT EXISTS placements (
  item_id TEXT NOT NULL,
  corpus_id TEXT NOT NULL REFERENCES corpora(id) ON DELETE CASCADE,
  category TEXT NOT NULL,
  path TEXT NOT NULL,
  confidence TEXT NOT NULL DEFAULT 'high',
  PRIMARY KEY (item_id, category)
);
CREATE INDEX IF NOT EXISTS idx_placements_corpus_category ON placements(corpus_id, category);
"""

class Store:
    def __init__(self, db_path: Optional[Path | str] = None):
        self.db_path: Path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA journal_mode=WAL")
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self):
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    # --- corpora ---
    def create_corpus(self, name: str, source_path: str, source_type: str) -> dict:
        corpus_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                "INSERT INTO corpora(id,name,source_path,source_type,created_at) VALUES (?,?,?,?,?)",
                (corpus_id, name, source_path, source_type, now))
            self._conn.commit()
        return {"id": corpus_id, "name": name, "source_path": source_path, "source_type": source_type, "created_at": now}

    def list_corpora(self) -> list[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM corpora ORDER BY created_at")
            rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            with self._lock:
                cur = self._conn.execute("SELECT COUNT(*) c FROM items WHERE corpus_id=?", (r["id"],))
                r["item_count"] = cur.fetchone()["c"]
        return rows

    def get_corpus(self, corpus_id: str) -> Optional[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM corpora WHERE id=?", (corpus_id,))
            row = cur.fetchone()
            if not row:
                return None
            d = dict(row)
            cur = self._conn.execute("SELECT COUNT(*) c FROM items WHERE corpus_id=?", (corpus_id,))
            d["item_count"] = cur.fetchone()["c"]
            return d

    def rename_corpus(self, corpus_id: str, new_name: str) -> Optional[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM corpora WHERE id=?", (corpus_id,))
            if not cur.fetchone():
                return None
            self._conn.execute("UPDATE corpora SET name=? WHERE id=?", (new_name, corpus_id))
            self._conn.commit()
            cur = self._conn.execute("SELECT * FROM corpora WHERE id=?", (corpus_id,))
            return dict(cur.fetchone())

    def delete_corpus(self, corpus_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("SELECT id FROM corpora WHERE id=?", (corpus_id,))
            if not cur.fetchone():
                return False
            self._conn.execute("DELETE FROM placements WHERE corpus_id=?", (corpus_id,))
            self._conn.execute("DELETE FROM trees WHERE corpus_id=?", (corpus_id,))
            self._conn.execute("DELETE FROM categories WHERE corpus_id=?", (corpus_id,))
            self._conn.execute("DELETE FROM items WHERE corpus_id=?", (corpus_id,))
            self._conn.execute("DELETE FROM corpora WHERE id=?", (corpus_id,))
            self._conn.commit()
            return True

    # --- items ---
    def add_items(self, corpus_id: str, items: list[dict]) -> list[dict]:
        out = []
        with self._lock:
            for it in items:
                iid = it.get("id") or str(uuid.uuid4())
                tags = it.get("tags", [])
                attrs = it.get("attributes", {})
                self._conn.execute(
                    "INSERT OR REPLACE INTO items(id,corpus_id,kind,title,excerpt,content,url,date,summary,tags,attributes,file_path,file_size,word_count,domain,source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (iid, corpus_id, it.get("kind","note"), it.get("title",""), it.get("excerpt",""),
                     it.get("content",""), it.get("url"), it.get("date"), it.get("summary",""),
                     json.dumps(tags), json.dumps(attrs), it.get("file_path"), it.get("file_size"),
                     it.get("word_count",0), it.get("domain"), it.get("source_file")))
                out.append({**it, "id": iid})
            self._conn.commit()
        return out

    def list_items(self, corpus_id: Optional[str]=None, category: Optional[str]=None) -> list[dict]:
        query = "SELECT * FROM items"
        params: list[Any] = []
        if corpus_id:
            query += " WHERE corpus_id=?"
            params.append(corpus_id)
        query += " ORDER BY title"
        with self._lock:
            cur = self._conn.execute(query, params)
            rows = [dict(r) for r in cur.fetchall()]
        # decode json
        for r in rows:
            try:
                r["tags"] = json.loads(r.get("tags") or "[]")
            except Exception:
                r["tags"] = []
            try:
                r["attributes"] = json.loads(r.get("attributes") or "{}")
            except Exception:
                r["attributes"] = {}
        if category and corpus_id:
            # attach placement
            plains = self.get_placements(corpus_id=corpus_id, category=category)
            mp = {p["item_id"]: p for p in plains}
            for r in rows:
                p = mp.get(r["id"])
                r["placement"] = p["path"] if p else "Uncategorized"
                r["confidence"] = p["confidence"] if p else "low"
        elif category:
            # category without corpus: attach for each corpus? ignore
            pass
        return rows

    def get_item(self, item_id: str) -> Optional[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM items WHERE id=?", (item_id,))
            row = cur.fetchone()
            if not row:
                return None
            d = dict(row)
        try:
            d["tags"] = json.loads(d.get("tags") or "[]")
        except Exception:
            d["tags"] = []
        try:
            d["attributes"] = json.loads(d.get("attributes") or "{}")
        except Exception:
            d["attributes"] = {}
        return d

    def update_item_tagging(self, item_id: str, tags: list[str], summary: str, attributes: dict):
        with self._lock:
            self._conn.execute("UPDATE items SET tags=?, summary=?, attributes=? WHERE id=?",
                               (json.dumps(tags), summary, json.dumps(attributes), item_id))
            self._conn.commit()

    # --- prompts ---
    def get_prompt(self, prompt_id: str) -> Optional[str]:
        with self._lock:
            cur = self._conn.execute("SELECT template FROM prompts WHERE id=?", (prompt_id,))
            row = cur.fetchone()
            return row["template"] if row else None

    def set_prompt(self, prompt_id: str, template: str):
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO prompts(id,template,updated_at) VALUES (?,?,?)",
                               (prompt_id, template, now))
            self._conn.commit()

    def list_prompts(self) -> list[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT id,template,updated_at FROM prompts ORDER BY id")
            return [dict(r) for r in cur.fetchall()]

    # --- categories / trees ---
    def set_categories(self, corpus_id: str, categories: list[dict]):
        with self._lock:
            self._conn.execute("DELETE FROM categories WHERE corpus_id=?", (corpus_id,))
            for c in categories:
                cid = f"{corpus_id}::{c['name']}"
                self._conn.execute("INSERT OR REPLACE INTO categories(id,corpus_id,name,description,example_tags) VALUES (?,?,?,?,?)",
                                   (cid, corpus_id, c["name"], c.get("description",""), json.dumps(c.get("example_tags",[]))))
            self._conn.commit()

    def get_categories(self, corpus_id: str) -> list[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM categories WHERE corpus_id=? ORDER BY name", (corpus_id,))
            rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            r["example_tags"] = json.loads(r.get("example_tags") or "[]")
        return rows

    def set_tree(self, corpus_id: str, category: str, tree_obj: dict):
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO trees(corpus_id,category,tree_json) VALUES (?,?,?)",
                               (corpus_id, category, json.dumps(tree_obj)))
            self._conn.commit()

    def get_tree(self, corpus_id: str, category: str) -> Optional[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT tree_json FROM trees WHERE corpus_id=? AND category=?", (corpus_id, category))
            row = cur.fetchone()
            if not row:
                return None
            return json.loads(row["tree_json"])

    def list_trees(self, corpus_id: str) -> list[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT category,tree_json FROM trees WHERE corpus_id=?", (corpus_id,))
            rows = cur.fetchall()
        return [{"category": r["category"], "tree": json.loads(r["tree_json"])} for r in rows]

    # --- placements ---
    def set_placements(self, corpus_id: str, category: str, placements: list[dict]):
        with self._lock:
            self._conn.execute("DELETE FROM placements WHERE corpus_id=? AND category=?", (corpus_id, category))
            for p in placements:
                self._conn.execute("INSERT OR REPLACE INTO placements(item_id,corpus_id,category,path,confidence) VALUES (?,?,?,?,?)",
                                   (p["item_id"], corpus_id, category, p["path"], p.get("confidence","high")))
            self._conn.commit()

    def get_placements(self, corpus_id: str, category: str) -> list[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT item_id,path,confidence FROM placements WHERE corpus_id=? AND category=?", (corpus_id, category))
            return [dict(r) for r in cur.fetchall()]

    def clear_organize(self, corpus_id: str):
        with self._lock:
            self._conn.execute("DELETE FROM placements WHERE corpus_id=?", (corpus_id,))
            self._conn.execute("DELETE FROM trees WHERE corpus_id=?", (corpus_id,))
            self._conn.execute("DELETE FROM categories WHERE corpus_id=?", (corpus_id,))
            self._conn.commit()
