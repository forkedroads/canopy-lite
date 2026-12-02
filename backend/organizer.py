"""Organizing pipeline Steps 1-4."""
from __future__ import annotations
import json
import math
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from backend.ember.runner import (
    mock_discover_categories, mock_build_tree, mock_classify,
    parse_2a_numbered, parse_2b_json, parse_2c_json,
    _unique_tags_with_counts, _flatten_leaves,
)

BATCH_SIZE = 15
MAX_WORKERS = 4
PDF_LIMIT = 20 * 1024 * 1024
IMAGE_LIMIT = 10 * 1024 * 1024

def _is_over_limit(item: dict) -> bool:
    kind = item.get("kind")
    size = item.get("file_size") or 0
    if kind == "pdf" and size > PDF_LIMIT:
        return True
    if kind == "image" and size > IMAGE_LIMIT:
        return True
    return False

def step1_tag_and_summarize(store, corpus_id: str, mode: str, client, progress_cb=None) -> list[dict]:
    from backend.sources import first_sentence
    items = store.list_items(corpus_id=corpus_id)
    total = len(items)
    done = 0
    # partition over-limit vs to-send
    to_send: list[dict] = []
    over: list[dict] = []
    for it in items:
        if _is_over_limit(it):
            over.append(it)
        else:
            to_send.append(it)
    results: dict[str, tuple[list[str], str, dict]] = {}
    # over-limit: no Ember call, placeholder tags [] -> will become Uncategorized unless classifier places via title?
    # For mock we can still give title-only tags to allow some placement; for live we give empty.
    # Decision: for both modes, over-limit items get tags from title only via mock helper if mode mock, else []
    for it in over:
        if mode == "mock":
            from backend.ember.client import _mock_tags
            tags = _mock_tags(it.get("title",""), "", it.get("kind","note"), [], it.get("file_path","") or it.get("title",""))
            # but mark as non-content-based: keep tags (filename/title based)
            summary = first_sentence(it.get("content","") or it.get("title","")) or (it.get("title","") + ".")
            from backend.ember.client import _mock_attributes
            attrs = _mock_attributes(it.get("title",""), it.get("content","") or "", it.get("kind","note"), tags)
            results[it["id"]] = (tags, summary, attrs)
        else:
            results[it["id"]] = ([], "", {"topic": "unknown", "type": it.get("kind","unknown"), "difficulty": "unknown",
                                      "diet": "unknown", "cuisine": "unknown", "course": "unknown",
                                      "main_ingredient": "unknown", "stack": "unknown", "language": "unknown"})
        done += 1
        if progress_cb:
            progress_cb(step="Pass 1", percent=round(done/max(1,total)*100), done=done, total=total)
    # batches
    batches = [to_send[i:i+BATCH_SIZE] for i in range(0, len(to_send), BATCH_SIZE)] if to_send else []
    def _run_batch(batch: list[dict]):
        payload = []
        for it in batch:
            iid = it["id"]
            existing = it.get("tags") or []
            payload.append({
                "item_id": iid,
                "id": iid,
                "title": it.get("title",""),
                "content": (it.get("content","") or "")[:2000],
                "kind": it.get("kind","note"),
                "url": it.get("url") or "",
                "existing_tags": existing,
                "file_path": it.get("file_path") or "",
            })
        if mode == "live":
            res = client.tag_batch(payload)
            return res
        else:
            return client.tag_batch(payload)
    if batches and mode == "live" and len(batches) > 1:
        # parallel
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(batches))) as ex:
            futures = [ex.submit(_run_batch, b) for b in batches]
            batch_results = [f.result() for f in futures]
    elif batches:
        batch_results = [_run_batch(b) for b in batches]
    else:
        batch_results = []
    # collect + missing-item retry once
    for batch, res_list in zip(batches, batch_results):
        got = {r.item_id: r for r in res_list}
        for it in batch:
            iid = it["id"]
            if iid in got:
                r = got[iid]
                results[iid] = (r.tags, r.summary, r.attributes)
                done += 1
                if progress_cb:
                    progress_cb(step="Pass 1", percent=round(done/max(1,total)*100), done=done, total=total)
            else:
                # retry once for just that item
                retry_payload = [{
                    "item_id": iid, "id": iid, "title": it.get("title",""),
                    "content": (it.get("content","") or "")[:2000],
                    "kind": it.get("kind","note"), "url": it.get("url") or "",
                    "existing_tags": it.get("tags") or [], "file_path": it.get("file_path") or "",
                }]
                try:
                    retry_res = client.tag_batch(retry_payload)
                except Exception:
                    retry_res = []
                ret = next((r for r in retry_res if r.item_id == iid), None)
                if ret:
                    results[iid] = (ret.tags, ret.summary, ret.attributes)
                else:
                    # fallback mock-style?
                    if mode == "mock":
                        from backend.ember.client import MockEmberClient
                        fb = MockEmberClient().tag_batch(retry_payload)
                        if fb:
                            results[iid] = (fb[0].tags, fb[0].summary, fb[0].attributes)
                        else:
                            results[iid] = ([], "", {})
                    else:
                        results[iid] = ([], "", {"topic": "unknown"})
                done += 1
                if progress_cb:
                    progress_cb(step="Pass 1", percent=round(done/max(1,total)*100), done=done, total=total)
    # persist
    for it in items:
        tags, summary, attrs = results.get(it["id"], ([], "", {}))
        store.update_item_tagging(it["id"], tags, summary, attrs)
    # reload items
    return store.list_items(corpus_id=corpus_id)

def _corpus_json(items: list[dict]) -> dict:
    docs = []
    for it in items:
        docs.append({
            "doc": it.get("title",""),
            "file": it.get("file_path") or it.get("url") or "",
            "tags": it.get("tags") or [],
        })
    return {"documents": docs}

def _unique_counts(items: list[dict]) -> list[dict]:
    docs = [{"doc": it.get("title",""), "tags": it.get("tags") or []} for it in items]
    uniq = _unique_tags_with_counts(docs)
    # uniq entries have tag, norm, count – convert to tree builder form
    return [{"tag": u["tag"], "norm": u["norm"], "count": u["count"]} for u in uniq]

def _prune_empty_tree(tree_obj: dict, placements: list[dict]) -> dict:
    tree = tree_obj.get("tree", [])
    category = tree_obj.get("category", "")
    counts: dict[str, int] = {}
    for p in placements:
        counts[p["path"]] = counts.get(p["path"], 0) + 1
    def prune_nodes(nodes: list[dict]) -> list[dict]:
        out: list[dict] = []
        for node in nodes:
            if "children" in node:
                kids = prune_nodes(node["children"])
                if kids:
                    out.append({"name": node["name"], "children": kids})
            elif "tags" in node:
                path = node.get("path", "")
                if counts.get(path, 0) > 0:
                    out.append(node)
                # else drop (empty folder)
        return out
    pruned = prune_nodes(tree)
    return {"category": category, "tree": pruned}

def _flatten_and_check(tree_obj: dict) -> tuple[list[dict], int, int]:
    # returns leaves, max_depth, max_width per level
    tree = tree_obj.get("tree", [])
    leaves = _flatten_leaves(tree)
    max_depth = 0
    for l in leaves:
        d = l["path"].count("/") + 1
        max_depth = max(max_depth, d)
    # width: max children per parent (including root)
    max_width = len(tree)
    def walk(nodes: list[dict]):
        nonlocal max_width
        for n in nodes:
            if "children" in n:
                max_width = max(max_width, len(n["children"]))
                walk(n["children"])
    walk(tree)
    return leaves, max_depth, max_width

def organize_corpus(store, corpus_id: str, mode: str, mock_client, live_client=None, progress_cb=None) -> dict:
    corpus = store.get_corpus(corpus_id)
    if not corpus:
        raise ValueError(f"Corpus not found: {corpus_id}")
    # seed prompts already ensured by app startup; ensure present
    tmpl_2a = store.get_prompt("2a")
    tmpl_2b = store.get_prompt("2b")
    tmpl_2c = store.get_prompt("2c")
    if not tmpl_2a or not tmpl_2b or not tmpl_2c:
        from backend.seeding import seed_prompts
        seed_prompts(store)
        tmpl_2a, tmpl_2b, tmpl_2c = store.get_prompt("2a"), store.get_prompt("2b"), store.get_prompt("2c")
    if progress_cb:
        progress_cb(step="Pass 1 — tag & summarize", percent=0, done=0, total=0)
    client = live_client if (mode == "live" and live_client is not None) else mock_client
    items = step1_tag_and_summarize(store, corpus_id, mode, client, progress_cb)
    if progress_cb:
        progress_cb(step="Step 2 — discover categories", percent=60, done=0, total=0)
    corpus_json = _corpus_json(items)
    # Step 2
    if mode == "live" and live_client is not None:
        # build replacements
        prompt = tmpl_2a.replace("{{CORPUS_JSON}}", json.dumps(corpus_json))
        # use live llm directly
        raw = live_client.call_llm(prompt)
        categories = parse_2a_numbered(raw)
        if not categories:
            raise RuntimeError(f"Live Step 2 returned no categories. Raw: {raw[:500]}")
    else:
        categories = mock_discover_categories(corpus_json, tmpl_2a)
    if not categories:
        categories = [{"name": "Topic", "description": "General topic.", "example_tags": []}]
    # limit 8
    categories = categories[:8]
    # basic sanitization: ensure names 1-2 words? parser already truncates; mock already 1-2
    store.set_categories(corpus_id, categories)
    uniq_counts = _unique_counts(items)
    uniq_json = json.dumps([{"tag": u["tag"], "count": u["count"]} for u in uniq_counts])
    # Step 3 + 4 per category
    for ci, cat in enumerate(categories):
        cat_name = cat["name"]
        if progress_cb:
            progress_cb(step=f"Step 3 — tree for {cat_name}", percent=60 + int((ci/len(categories))*20), done=ci, total=len(categories))
        # Step 3 tree
        if mode == "live" and live_client is not None:
            prompt3 = tmpl_2b.replace("{{CATEGORY}}", cat_name).replace("{{UNIQUE_TAGS_JSON}}", uniq_json)
            raw3 = live_client.call_llm(prompt3)
            tree_obj = parse_2b_json(raw3, cat_name)
        else:
            # mock: candidate tags = those in category example_tags (full bucket for mock)
            # build norm map
            ex_norms = set()
            for t in (cat.get("example_tags") or []):
                from backend.ember.runner import _normalize_tag
                ex_norms.add(_normalize_tag(str(t)))
            # If example_tags empty, fallback to all uniq (single category case)
            if not ex_norms:
                cand = [{"tag": u["tag"], "count": u["count"]} for u in uniq_counts]
            else:
                cand = [{"tag": u["tag"], "count": u["count"]} for u in uniq_counts if u["norm"] in ex_norms]
                if not cand:
                    cand = [{"tag": u["tag"], "count": u["count"]} for u in uniq_counts]
            # also include example tags not in uniq (shouldn't happen) with count 1
            seen_norms = {u["norm"] for u in uniq_counts}
            # no need
            _ = seen_norms
            tree_obj = mock_build_tree(cat_name, cand)
            # enforce stored-prompt usage: tree building reads template (mock still validates placeholders)
            assert "{{CATEGORY}}" in tmpl_2b and "{{UNIQUE_TAGS_JSON}}" in tmpl_2b
        # store raw tree temporarily (pruned after placement)
        # Step 4 deterministic
        if progress_cb:
            progress_cb(step=f"Step 4 — place for {cat_name}", percent=60 + int(((ci+1)/len(categories))*30), done=ci+1, total=len(categories))
        leaves, _, _ = _flatten_and_check(tree_obj)
        # build norm->leaf mapping
        from backend.ember.runner import _normalize_tag, _singular
        # leaf tags normalized
        leaf_infos = []
        for idx, leaf in enumerate(tree_obj.get("tree", []) and _flatten_leaves(tree_obj["tree"]) or []):
            norms = set()
            for t in leaf["tags"]:
                n = _normalize_tag(str(t))
                norms.add(n)
                norms.add(_singular(n))
            leaf_infos.append({**leaf, "norms": norms, "order": idx})
        # order already by flatten order
        placements: list[dict] = []
        unmapped: list[dict] = []
        for it in items:
            doc_norms = set()
            for t in (it.get("tags") or []):
                n = _normalize_tag(str(t))
                doc_norms.add(n)
                doc_norms.add(_singular(n))
            matches = [li for li in leaf_infos if (doc_norms & li["norms"])]
            if matches:
                # deepest wins (path depth), tree order breaks ties (order first)
                matches.sort(key=lambda x: (-(x["path"].count("/")), x["order"]))
                best = matches[0]
                placements.append({"item_id": it["id"], "path": best["path"], "confidence": "high"})
            else:
                unmapped.append({"item_id": it["id"], "doc": it.get("title",""), "tags": it.get("tags") or []})
        # classifier for unmapped
        allowed_paths = [li["path"] for li in leaf_infos]
        if unmapped:
            if mode == "live" and live_client is not None:
                allowed_json = json.dumps(allowed_paths)
                # Batch the classifier: one mega-call for every unmapped doc
                # times out on large corpora (the prompt asks for ~50 a batch).
                assigns = []
                for b_start in range(0, len(unmapped), 50):
                    batch = unmapped[b_start:b_start + 50]
                    unmapped_json = json.dumps(batch)
                    prompt4 = tmpl_2c.replace("{{CATEGORY}}", cat_name).replace("{{ALLOWED_PATHS_JSON}}", allowed_json).replace("{{UNMAPPED_DOCS_JSON}}", unmapped_json)
                    raw4 = live_client.call_llm(prompt4)
                    assigns.extend(parse_2c_json(raw4, allowed_paths))
                # ensure every unmapped has answer; missing -> Uncategorized
                got = {a["item_id"]: a for a in assigns}
                for doc in unmapped:
                    iid = doc["item_id"]
                    a = got.get(iid)
                    if not a:
                        placements.append({"item_id": iid, "path": "Uncategorized", "confidence": "low"})
                    else:
                        placements.append({"item_id": iid, "path": a["assigned_path"], "confidence": a["confidence"]})
            else:
                assigns = mock_classify(cat_name, allowed_paths, unmapped, tree_obj)
                for a in assigns:
                    placements.append({"item_id": a["item_id"], "path": a["assigned_path"], "confidence": a["confidence"]})
                # mock_classify returns entry for every unmapped
        # prune empty leaves after placement
        pruned_tree = _prune_empty_tree(tree_obj, placements)
        # if pruned tree becomes empty but placements exist to Uncategorized, keep empty tree (placements to Uncategorized are not in tree)
        store.set_tree(corpus_id, cat_name, pruned_tree)
        store.set_placements(corpus_id, cat_name, placements)
    if progress_cb:
        progress_cb(step="Done", percent=100, done=len(items), total=len(items))
    # reload categories/trees for response
    final_cats = store.get_categories(corpus_id)
    final_trees = store.list_trees(corpus_id)
    return {"corpus_id": corpus_id, "categories": final_cats, "trees": final_trees, "item_count": len(items)}
