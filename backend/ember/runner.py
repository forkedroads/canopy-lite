"""Stored-prompt runner for Steps 2-4 (mock + live)."""
from __future__ import annotations
import json
import math
import re
from collections import Counter
from typing import Any

from backend.ember.client import normalize_tags_value

GENERIC_IGNORE = {"unknown", "recipe", "document", "note", "file", "misc", "general"}

def _normalize_tag(t: str) -> str:
    t = (t or "").strip().lower()
    t = t.replace('-', ' ').replace('_', ' ')
    t = re.sub(r'\s+', ' ', t).strip()
    return t

def _singular(tag: str) -> str:
    # light singularization for matching: strip trailing s if len>4 and ends with s not ss
    if len(tag) > 4 and tag.endswith('s') and not tag.endswith('ss'):
        return tag[:-1]
    return tag

def _doc_tag_sets(documents: list[dict]) -> list[set[str]]:
    out: list[set[str]] = []
    for d in documents:
        s = set()
        for t in (d.get("tags") or []):
            n = _normalize_tag(str(t))
            if n:
                s.add(n)
        out.append(s)
    return out

def _unique_tags_with_counts(documents: list[dict]) -> list[dict]:
    """Normalized counts, preserving first original spelling."""
    # map normalized -> (original, count docs using it, count occurrences)
    doc_counts: Counter = Counter()
    orig_map: dict[str, str] = {}
    for d in documents:
        seen_in_doc: set[str] = set()
        for t in (d.get("tags") or []):
            raw = str(t).strip()
            if not raw:
                continue
            n = _normalize_tag(raw)
            if not n:
                continue
            if n not in orig_map:
                orig_map[n] = raw.lower() if raw.islower() else raw.strip().lower()
                # keep original as lowercased version (tags are lowercased per spec)
                # but preserve exact original spelling: use lowercased raw
                orig_map[n] = raw.lower()
            seen_in_doc.add(n)
        for n in seen_in_doc:
            doc_counts[n] += 1
    # filter ignored generic/placeholder
    filtered: dict[str, int] = {}
    n_docs = max(1, len(documents))
    for norm, cnt in doc_counts.items():
        if norm in GENERIC_IGNORE or _singular(norm) in GENERIC_IGNORE:
            continue
        # generic corpus-wide: appears in >80% docs
        if n_docs >= 4 and cnt / n_docs > 0.8:
            continue
        filtered[norm] = cnt
    # produce sorted list by -count, normalized
    items = [{"tag": orig_map[n], "norm": n, "count": c} for n, c in filtered.items()]
    items.sort(key=lambda x: (-x["count"], x["norm"]))
    return items

def _partition_list(lst: list, n: int) -> list[list]:
    if n <= 0:
        return [lst]
    if n == 1:
        return [list(lst)]
    parts: list[list] = []
    per = math.ceil(len(lst) / n)
    for i in range(0, len(lst), per):
        parts.append(lst[i:i+per])
    # if rounding created more than n, merge last
    while len(parts) > n:
        parts[-2].extend(parts.pop())
    return parts

def _folder_name(tag: str) -> str:
    words = _normalize_tag(tag).split()
    if not words:
        return "General"
    if len(words) == 1:
        return words[0].capitalize()
    # 2 words max
    return f"{words[0].capitalize()} {words[1].capitalize()}"

def mock_discover_categories(corpus_json: dict, template: str | None = None) -> list[dict]:
    documents = corpus_json.get("documents", [])
    uniq = _unique_tags_with_counts(documents)
    uniq_norms = [u["norm"] for u in uniq]
    counts_by_norm = {u["norm"]: u["count"] for u in uniq}
    orig_by_norm = {u["norm"]: u["tag"] for u in uniq}
    if not uniq_norms:
        return [{"name": "Topic", "description": "General topic for this collection.", "example_tags": []}]
    n_cat = max(1, min(8, (len(uniq_norms) + 6) // 7))
    # ensure at least 1, at most 8, and not more than len
    n_cat = min(n_cat, len(uniq_norms))
    buckets = _partition_list(uniq_norms, n_cat)
    cats: list[dict] = []
    used_names: set[str] = set()
    for b_idx, bucket in enumerate(buckets):
        if not bucket:
            continue
        first = orig_by_norm[bucket[0]]
        name = _folder_name(first)
        # dedupe
        base = name
        k = 2
        while name in used_names:
            name = f"{base} {k}"
            k += 1
        used_names.add(name)
        example_tags = [orig_by_norm[n] for n in bucket]
        desc = f"This category groups tags such as {', '.join(example_tags[:3])} that describe {name.lower()} in this collection."
        cats.append({"name": name, "description": desc, "example_tags": example_tags})
    return cats

def mock_build_tree(category: str, candidate_tags: list[dict]) -> dict:
    # candidate_tags: [{"tag": original, "count": int}] already filtered to category (by organizer for mock)
    # sort by -count, tag
    cands = sorted(candidate_tags, key=lambda x: (-x.get("count", 0), str(x.get("tag", "")).lower()))
    tags_only = [str(c["tag"]) for c in cands]
    if not tags_only:
        return {"category": category, "tree": []}
    if len(tags_only) <= 8:
        tree = []
        used: set[str] = set()
        for tag in tags_only:
            name = _folder_name(tag)
            if name in used:
                # disambiguate with second word if available else index
                words = _normalize_tag(tag).split()
                name = f"{words[0].capitalize()} {words[1].capitalize() if len(words)>1 else 'Group'}"
                # if still dup, add number
                i = 2
                while name in used:
                    name = f"{_folder_name(tag)} {i}"
                    i += 1
            used.add(name)
            tree.append({"name": name, "path": f"{category}/{name}", "tags": [tag]})
        return {"category": category, "tree": tree}
    if len(tags_only) <= 24:
        n_groups = math.ceil(len(tags_only) / 8)
        groups = _partition_list(tags_only, n_groups)
        tree = []
        used_sub: set[str] = set()
        for group in groups:
            sub_name = _folder_name(group[0])
            if sub_name in used_sub:
                i = 2
                base = sub_name
                while sub_name in used_sub:
                    sub_name = f"{base} {i}"
                    i += 1
            used_sub.add(sub_name)
            children = []
            used_leaf: set[str] = set()
            for tag in group:
                leaf_name = _folder_name(tag)
                if leaf_name in used_leaf:
                    i = 2
                    base = leaf_name
                    while leaf_name in used_leaf:
                        leaf_name = f"{base} {i}"
                        i += 1
                used_leaf.add(leaf_name)
                children.append({"name": leaf_name, "path": f"{category}/{sub_name}/{leaf_name}", "tags": [tag]})
            tree.append({"name": sub_name, "children": children})
        return {"category": category, "tree": tree}
    # large: multi-tag leaves
    tple = math.ceil(len(tags_only) / 48)
    leaves: list[list[str]] = [tags_only[i:i+tple] for i in range(0, len(tags_only), tple)]
    n_subs = math.ceil(len(leaves) / 8)
    sub_groups = _partition_list(leaves, n_subs)
    tree = []
    used_sub = set()
    for sub_leaves in sub_groups:
        first_tag = sub_leaves[0][0]
        sub_name = _folder_name(first_tag)
        if sub_name in used_sub:
            i = 2
            base = sub_name
            while sub_name in used_sub:
                sub_name = f"{base} {i}"
                i += 1
        used_sub.add(sub_name)
        children = []
        used_leaf: set[str] = set()
        for leaf_tags in sub_leaves:
            leaf_name = _folder_name(leaf_tags[0])
            if leaf_name in used_leaf:
                i = 2
                base = leaf_name
                while leaf_name in used_leaf:
                    leaf_name = f"{base} {i}"
                    i += 1
            used_leaf.add(leaf_name)
            children.append({"name": leaf_name, "path": f"{category}/{sub_name}/{leaf_name}", "tags": list(leaf_tags)})
        tree.append({"name": sub_name, "children": children})
    return {"category": category, "tree": tree}

def _flatten_leaves(tree: list[dict], depth: int = 1) -> list[dict]:
    leaves: list[dict] = []
    for node in tree:
        if "children" in node and isinstance(node["children"], list):
            leaves.extend(_flatten_leaves(node["children"], depth=depth+1))
        elif "tags" in node:
            path = node.get("path", node.get("name", ""))
            d = path.count("/") + 1 if path else depth
            leaves.append({"name": node.get("name",""), "path": path, "tags": list(node.get("tags", [])), "depth": d, "order": len(leaves)})
    # order already reflects traversal order; depth computed from path
    return leaves

def mock_classify(category: str, allowed_paths: list[str], unmapped: list[dict], tree_obj: dict) -> list[dict]:
    tree = tree_obj.get("tree", []) if isinstance(tree_obj, dict) else []
    leaves = _flatten_leaves(tree)
    path_to_tags: dict[str, list[str]] = {l["path"]: l["tags"] for l in leaves}
    # also map norm tags
    out: list[dict] = []
    for doc in unmapped:
        iid = doc.get("item_id") or doc.get("id") or ""
        doc_words: set[str] = set()
        for w in re.findall(r"[a-z0-9]+", ((doc.get("doc","") or "") + " " + (doc.get("title","") or "")).lower()):
            if len(w) >= 3 and w not in {"the","and","for","with","that","this","from"}:
                doc_words.add(_normalize_tag(w))
                doc_words.add(_singular(_normalize_tag(w)))
        for t in (doc.get("tags") or []):
            doc_words.add(_normalize_tag(str(t)))
            doc_words.add(_singular(_normalize_tag(str(t))))
        best_path = "Uncategorized"
        best_score = 0
        best_conf = "low"
        for p in allowed_paths:
            leaf_tags = path_to_tags.get(p, [])
            leaf_words: set[str] = set()
            for lt in leaf_tags:
                leaf_words.add(_normalize_tag(str(lt)))
                leaf_words.add(_singular(_normalize_tag(str(lt))))
                for w in _normalize_tag(str(lt)).split():
                    leaf_words.add(_normalize_tag(w))
            score = len(doc_words & leaf_words)
            if score > best_score:
                best_score = score
                best_path = p
                best_conf = "high" if score >= 2 else "medium"
        if best_score == 0:
            out.append({"item_id": iid, "assigned_path": "Uncategorized", "confidence": "low"})
        else:
            out.append({"item_id": iid, "assigned_path": best_path, "confidence": best_conf})
    return out

# ---- live parsing ----

def parse_2a_numbered(text: str) -> list[dict]:
    # Try JSON first
    txt = (text or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    # JSON array?
    start = txt.find('[')
    end = txt.rfind(']')
    if start != -1 and end != -1 and end > start:
        try:
            data = json.loads(txt[start:end+1])
            if isinstance(data, list):
                cats = []
                for entry in data:
                    if isinstance(entry, dict):
                        cats.append({
                            "name": str(entry.get("name") or entry.get("category") or "").strip(),
                            "description": str(entry.get("description") or "").strip(),
                            "example_tags": normalize_tags_value(entry.get("example_tags") or entry.get("tags") or []),
                        })
                cats = [c for c in cats if c["name"]]
                if cats:
                    return cats[:8]
        except Exception:
            pass
    # numbered list parsing
    cats: list[dict] = []
    # split by lines starting with number.
    pattern = re.compile(r'^\s*\d+\.\s*(.*)$', re.MULTILINE)
    matches = list(pattern.finditer(txt))
    if not matches:
        return []
    for idx, m in enumerate(matches):
        start_pos = m.start()
        end_pos = matches[idx+1].start() if idx+1 < len(matches) else len(txt)
        block = txt[start_pos:end_pos]
        # category name: bold **X** or first phrase before — : or .
        name = ""
        bold = re.search(r'\*\*(.+?)\*\*', block)
        if bold:
            name = bold.group(1).strip()
        else:
            # first line after number
            first = block.splitlines()[0] if block.splitlines() else ""
            first = re.sub(r'^\s*\d+\.\s*', '', first).strip()
            # strip leading ** etc
            first = first.strip('*').strip()
            # split on — or : or -
            parts = re.split(r'\s*[—\-:]\s*', first, maxsplit=1)
            name = parts[0].strip().strip('*').strip()
        # description: line with Description:
        desc = ""
        dm = re.search(r'Description\s*[—\-:]?\s*(.*)', block, re.IGNORECASE)
        if dm:
            desc = dm.group(1).strip().splitlines()[0].strip() if dm.group(1).strip() else ""
        # example tags: after Example Tags
        ex: list[str] = []
        em = re.search(r'Example Tags\s*[—\-:]?\s*(.*)', block, re.IGNORECASE | re.DOTALL)
        if em:
            raw = em.group(1).strip()
            # take first line/list until next category (already block) – split by comma/pipe/bracket
            raw = raw.strip('[]')
            ex = normalize_tags_value(raw)
            # cap 8
            ex = ex[:8]
        # clean name: keep 1-2 words, title-case handling not enforced
        name = name.strip()
        # remove trailing spaces
        if name:
            cats.append({"name": name, "description": desc or f"Category {name}.", "example_tags": ex})
    # limit 8, ensure names simple (strip & / and -> keep first word? Leave as is but truncate)
    out: list[dict] = []
    for c in cats[:8]:
        nm = c["name"].replace("&", "and").replace("/", " ")
        nm = re.sub(r'\s+', ' ', nm).strip()
        # keep at most 2 words: take first 2
        words = nm.split()
        if len(words) > 2:
            nm = " ".join(words[:2])
        out.append({"name": nm, "description": c["description"], "example_tags": c["example_tags"]})
    return out

def parse_2b_json(text: str, category: str) -> dict:
    txt = (text or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    start = txt.find('{')
    end = txt.rfind('}')
    if start != -1 and end != -1 and end > start:
        txt = txt[start:end+1]
    data = json.loads(txt)
    if isinstance(data, dict) and "tree" in data:
        cat = data.get("category") or category
        tree = data.get("tree") or []
        return {"category": cat, "tree": tree}
    if isinstance(data, list):
        return {"category": category, "tree": data}
    return {"category": category, "tree": []}

def parse_2c_json(text: str, allowed: list[str]) -> list[dict]:
    txt = (text or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    start = txt.find('{')
    end = txt.rfind('}')
    if start != -1 and end != -1 and end > start:
        txt = txt[start:end+1]
    data = json.loads(txt)
    assigns: list[dict] = []
    if isinstance(data, dict) and "assignments" in data:
        assigns = data["assignments"]
    elif isinstance(data, list):
        assigns = data
    allowed_set = set(allowed) | {"Uncategorized"}
    out = []
    for a in assigns:
        iid = a.get("item_id") or a.get("id") or ""
        path = a.get("assigned_path") or a.get("path") or "Uncategorized"
        conf = (a.get("confidence") or "low").lower()
        if conf not in ("high", "medium", "low"):
            conf = "low"
        if path not in allowed_set:
            path = "Uncategorized"
            conf = "low"
        if conf == "low":
            path = "Uncategorized"
        out.append({"item_id": iid, "assigned_path": path, "confidence": conf})
    return out
