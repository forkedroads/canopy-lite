"""Folder and CSV scanning."""
from __future__ import annotations
import csv
import io
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

def strip_frontmatter(content: str) -> str:
    if content.startswith("---"):
        lines = content.splitlines()
        # find closing ---
        for i in range(1, min(len(lines), 50)):
            if lines[i].strip() == "---":
                return "\n".join(lines[i+1:])
        return content
    return content

def first_sentence(text: str, limit: int = 400) -> str:
    cleaned = strip_frontmatter(text).strip()
    cleaned = re.sub(r'^#+\s+', '', cleaned, flags=re.MULTILINE)
    cleaned = cleaned.strip()
    if not cleaned:
        return ""
    # normalize whitespace
    flat = re.sub(r'\s+', ' ', cleaned).strip()
    # find first sentence ending . ! ? followed by space+upper or end
    m = re.search(r'[.!?](?:\s|$)', flat)
    if m:
        s = flat[:m.end()].strip()
        return s[:limit]
    # fallback first line up to limit
    line = flat[:limit].strip()
    if line and not line.endswith(('.', '!', '?')):
        line += '.'
    return line

def title_from_md(path: Path, content: str) -> str:
    for line in content.splitlines()[:20]:
        line = line.strip()
        if line.startswith('# '):
            return line[2:].strip()
        if line.startswith('## '):
            return line[3:].strip()
    return path.stem.replace('_', ' ').replace('-', ' ')

def domain_of(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""

def _count_words(text: str) -> int:
    return len(text.split()) if text else 0

def _file_meta(path: Path) -> tuple[int, str]:
    try:
        st = path.stat()
        dt = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()
        return st.st_size, dt
    except Exception:
        return 0, datetime.now(timezone.utc).isoformat()

def parse_csv_text(csv_path: Path, content_bytes: bytes | None = None) -> tuple[list[dict], int]:
    """Return (bookmark item dicts, skipped count). Handles Raindrop and URL list."""
    items: list[dict] = []
    skipped = 0
    text = ""
    if content_bytes is not None:
        text = content_bytes.decode('utf-8', errors='replace')
    else:
        try:
            text = csv_path.read_text(encoding='utf-8', errors='replace')
        except Exception:
            return [], 1
    # detect header
    lines = text.splitlines()
    # find first non-empty line for header detection
    first_nonempty = None
    for ln in lines:
        if ln.strip():
            first_nonempty = ln
            break
    is_raindrop = False
    if first_nonempty:
        low = first_nonempty.lower()
        # header contains title and url (allow link alias)
        if ('title' in low) and ('url' in low or 'link' in low):
            # verify it parses as CSV header with those names
            is_raindrop = True
    if is_raindrop:
        reader = csv.DictReader(io.StringIO(text))
        # normalize fieldnames
        fn_map: dict[str, str] = {}
        for fn in (reader.fieldnames or []):
            fn_map[fn] = fn.strip().lower()
        # build row iterator
        for row in reader:
            # tag rows with no title and no url are skipped
            def get(candidates: list[str]) -> str:
                for k, v in row.items():
                    if k is None:
                        continue
                    if k.strip().lower() in candidates:
                        return (v or "").strip()
                return ""
            title = get(['title', 'name'])
            url = get(['url', 'link', 'href'])
            excerpt = get(['excerpt', 'description', 'summary', 'content'])
            created = get(['created', 'date', 'created_at', 'added'])
            tags_raw = get(['tags', 'tag', 'labels'])
            if not title and not url:
                skipped += 1
                continue
            if not url and title:
                # title-only row without url: keep as bookmark? spec says rows with no title and no URL skipped, so title-only kept
                # but bookmark needs url; keep with empty url? We keep it as bookmark with domain empty
                pass
            if not title and url:
                # derive title from url
                parsed = urlparse(url)
                title = parsed.netloc or url
                last = parsed.path.rstrip('/').split('/')[-1] if parsed.path else ''
                if last:
                    title = f"{parsed.netloc} — {last}"
                else:
                    title = parsed.netloc or url
            # parse tags: split by comma/semicolon
            existing_tags: list[str] = []
            if tags_raw:
                parts = re.split(r'[,;]', tags_raw)
                for p in parts:
                    p = p.strip().lower()
                    if p:
                        existing_tags.append(p)
            domain = domain_of(url) if url else ""
            content = excerpt or title
            items.append({
                "id": str(uuid.uuid4()),
                "kind": "bookmark",
                "title": title,
                "excerpt": (excerpt or title)[:500],
                "content": content[:5000],
                "url": url or None,
                "date": created or datetime.now(timezone.utc).isoformat(),
                "summary": "",
                "tags": existing_tags,
                "attributes": {},
                "file_path": str(csv_path) if csv_path.exists() else None,
                "file_size": 0,
                "word_count": _count_words(content),
                "domain": domain or None,
                "source_file": csv_path.name,
            })
        return items, skipped
    else:
        # plain URL list, one per line
        for ln in lines:
            s = ln.strip()
            if not s:
                skipped += 1
                continue
            # if line looks like CSV with commas and has no url? treat as skipped if no url-like
            # plain list: each non-empty line expected to be url; if starts with http, treat as bookmark
            if s.lower().startswith(('http://', 'https://')):
                url = s
                parsed = urlparse(url)
                last = parsed.path.rstrip('/').split('/')[-1] if parsed.path else ''
                title = f"{parsed.netloc} — {last}" if last else (parsed.netloc or url)
                if not title.strip():
                    title = url
                items.append({
                    "id": str(uuid.uuid4()),
                    "kind": "bookmark",
                    "title": title,
                    "excerpt": title[:500],
                    "content": title[:5000],
                    "url": url,
                    "date": datetime.now(timezone.utc).isoformat(),
                    "summary": "",
                    "tags": [],
                    "attributes": {},
                    "file_path": str(csv_path) if csv_path.exists() else None,
                    "file_size": 0,
                    "word_count": _count_words(title),
                    "domain": domain_of(url) or None,
                    "source_file": csv_path.name,
                })
            else:
                # line without URL and without title? If line is comma row etc, treat as skipped
                # But if line is a plain title without url, spec says rows with no title and no URL skipped
                # Plain list lines are URLs, so non-URL line is malformed -> skipped
                # However to be lenient, if line has comma, try to parse as csv row with title/url?
                # For plain list files, just skip non-url lines
                skipped += 1
        # Remove trailing empty-line overcount: splitlines() does not create trailing empty for final \n,
        # but a file with trailing blank line that ends with \n\n would have empty line; we keep count.
        # Self-check: CSV with one good row and one empty row: if Raindrop empty row is ",,,," that counts as 1 skipped already above.
        # For plain list, empty line counts as 1 skipped – ok.
        return items, skipped

def _read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding='utf-8', errors='replace')
    except Exception:
        return ""

def scan_path(root: Path) -> tuple[str, str, list[dict], int]:
    """Scan a folder or CSV file. Returns (corpus_name, source_type, items, skipped)."""
    if not root.exists():
        raise FileNotFoundError(f"Path not found: {root}")
    items: list[dict] = []
    skipped = 0
    if root.is_file():
        suffix = root.suffix.lower()
        size, dt = _file_meta(root)
        if suffix == ".csv":
            csv_items, csv_skipped = parse_csv_text(root)
            skipped += csv_skipped
            items.extend(csv_items)
            name = root.stem.replace('_', ' ').replace('-', ' ') or root.name
            return name, "csv", items, skipped
        elif suffix == ".md":
            content = _read_text_file(root)
            title = title_from_md(root, content)
            excerpt = strip_frontmatter(content)[:500]
            items.append({
                "id": str(uuid.uuid4()),
                "kind": "note",
                "title": title,
                "excerpt": excerpt,
                "content": content[:8000],
                "url": None,
                "date": dt,
                "summary": "",
                "tags": [],
                "attributes": {},
                "file_path": str(root),
                "file_size": size,
                "word_count": _count_words(strip_frontmatter(content)),
                "domain": None,
                "source_file": None,
            })
            return root.stem.replace('_', ' ').replace('-', ' '), "file", items, skipped
        elif suffix == ".pdf":
            from backend.pdf_utils import extract_pdf_text
            txt = extract_pdf_text(root, max_pages=10)
            title = root.stem.replace('_', ' ').replace('-', ' ')
            items.append({
                "id": str(uuid.uuid4()),
                "kind": "pdf",
                "title": title,
                "excerpt": txt[:500],
                "content": txt[:8000],
                "url": None,
                "date": dt,
                "summary": "",
                "tags": [],
                "attributes": {},
                "file_path": str(root),
                "file_size": size,
                "word_count": _count_words(txt),
                "domain": None,
                "source_file": None,
            })
            return root.stem.replace('_', ' ').replace('-', ' '), "file", items, skipped
        elif suffix in IMAGE_EXTS:
            title = root.stem.replace('_', ' ').replace('-', ' ')
            items.append({
                "id": str(uuid.uuid4()),
                "kind": "image",
                "title": title,
                "excerpt": title[:500],
                "content": "",
                "url": None,
                "date": dt,
                "summary": "",
                "tags": [],
                "attributes": {},
                "file_path": str(root),
                "file_size": size,
                "word_count": 0,
                "domain": None,
                "source_file": None,
            })
            return root.stem.replace('_', ' ').replace('-', ' '), "file", items, skipped
        else:
            skipped += 1
            raise ValueError(f"Unsupported file type: {root.suffix} (use .md, .pdf, image, or .csv)")
    # directory walk
    from backend.pdf_utils import extract_pdf_text
    for dirpath, dirnames, filenames in root.walk() if hasattr(root, 'walk') else []:
        pass
    # use os.walk for ordering
    import os
    for cur, dirs, files in os.walk(root, topdown=True):
        # skip hidden folders (starting with .)
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for fname in files:
            if fname.startswith('.'):
                skipped += 1
                continue
            fpath = Path(cur) / fname
            suffix = fpath.suffix.lower()
            size, dt = _file_meta(fpath)
            if suffix == ".md":
                content = _read_text_file(fpath)
                title = title_from_md(fpath, content)
                excerpt = strip_frontmatter(content)[:500]
                items.append({
                    "id": str(uuid.uuid4()),
                    "kind": "note",
                    "title": title,
                    "excerpt": excerpt,
                    "content": content[:8000],
                    "url": None,
                    "date": dt,
                    "summary": "",
                    "tags": [],
                    "attributes": {},
                    "file_path": str(fpath),
                    "file_size": size,
                    "word_count": _count_words(strip_frontmatter(content)),
                    "domain": None,
                    "source_file": None,
                })
            elif suffix == ".pdf":
                txt = extract_pdf_text(fpath, max_pages=10)
                title = fpath.stem.replace('_', ' ').replace('-', ' ')
                items.append({
                    "id": str(uuid.uuid4()),
                    "kind": "pdf",
                    "title": title,
                    "excerpt": txt[:500],
                    "content": txt[:8000],
                    "url": None,
                    "date": dt,
                    "summary": "",
                    "tags": [],
                    "attributes": {},
                    "file_path": str(fpath),
                    "file_size": size,
                    "word_count": _count_words(txt),
                    "domain": None,
                    "source_file": None,
                })
            elif suffix in IMAGE_EXTS:
                title = fpath.stem.replace('_', ' ').replace('-', ' ')
                items.append({
                    "id": str(uuid.uuid4()),
                    "kind": "image",
                    "title": title,
                    "excerpt": title[:500],
                    "content": "",
                    "url": None,
                    "date": dt,
                    "summary": "",
                    "tags": [],
                    "attributes": {},
                    "file_path": str(fpath),
                    "file_size": size,
                    "word_count": 0,
                    "domain": None,
                    "source_file": None,
                })
            elif suffix == ".csv":
                csv_items, csv_skipped = parse_csv_text(fpath)
                items.extend(csv_items)
                skipped += csv_skipped
            else:
                skipped += 1
    name = root.name or "Folder"
    return name, "folder", items, skipped

