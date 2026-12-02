"""Ember clients: mock and live behind one interface."""
from __future__ import annotations
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable

META_BASE_URL = "https://api.meta.ai/v1"
META_MODEL = "muse-ember-1.0"

STOPWORDS = {
    "the","and","for","with","that","this","from","have","are","was","were","will","would","could","should",
    "there","their","about","which","when","where","what","how","all","any","can","had","has","her","his","she",
    "they","them","then","than","who","whom","into","over","after","before","between","through","during","also",
    "have","been","being","more","most","other","some","such","only","own","same","so","tan","too","very",
    "just","like","over","under","again","further","once","here","there","when","where","why","how","what",
    "while","until","per","via","using","used","use","make","made","many","much","well","really","even","still",
    "well","very","just","also","even","still","ever","never","always","often","sometimes","usually","already",
    "one","two","three","first","second","third","part","chapter","section","less","each","every","either","both",
    "note","notes","document","file","pdf","image","markdown","content","text","data","item","corpus","folder",
}

@dataclass
class TagResult:
    item_id: str
    tags: list[str]
    summary: str
    attributes: dict

def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())

def _first_sentence_mock(text: str, title: str = "") -> str:
    from backend.sources import first_sentence
    s = first_sentence(text or title or "")
    return s if s else (title + "." if title else "Summary unavailable.")

def _mock_tags(title: str, content: str, kind: str, existing_tags: list[str] | None, filename: str = "") -> list[str]:
    existing_tags = existing_tags or []
    if kind == "image":
        stem = filename or title
        toks = _tokens(stem.replace('_', ' ').replace('-', ' '))
        filt = [t for t in toks if len(t) >= 3 and t not in STOPWORDS]
        # dedupe preserve order
        seen: list[str] = []
        for t in filt:
            if t not in seen:
                seen.append(t)
        if len(seen) >= 3:
            return seen[:5]
        # pad with generic image words if filename uninformative
        pads = ["photo", "snapshot", "image", "capture"]
        for p in pads:
            if len(seen) >= 3:
                break
            if p not in seen:
                seen.append(p)
        return seen[:5]
    # text-like
    title_toks = _tokens(title)
    content_toks = _tokens(content)
    cnt: Counter = Counter()
    for t in title_toks:
        if len(t) >= 3 and t not in STOPWORDS:
            cnt[t] += 2
    for t in content_toks:
        if len(t) >= 3 and t not in STOPWORDS:
            cnt[t] += 1
    ranked = sorted(cnt.items(), key=lambda x: (-x[1], x[0]))
    tags: list[str] = []
    for tag, _ in ranked:
        if tag not in tags:
            tags.append(tag)
        if len(tags) >= 5:
            break
    # incorporate existing bookmark tags first if present (they are strong signals)
    if existing_tags:
        norm_existing = [t.strip().lower() for t in existing_tags if t.strip()]
        merged: list[str] = []
        for t in norm_existing:
            # split phrase into single words? keep phrase as single tag if two words
            # for mock we keep as-is lowercased
            if t not in merged and t not in STOPWORDS:
                merged.append(t)
        for t in tags:
            if t not in merged:
                merged.append(t)
        tags = merged[:5]
    if len(tags) < 3:
        # pad from title words
        for t in title_toks:
            if len(t) >= 3 and t not in STOPWORDS and t not in tags:
                tags.append(t)
            if len(tags) >= 3:
                break
    if len(tags) < 3:
        for t in content_toks:
            if len(t) >= 2 and t not in tags:
                tags.append(t)
            if len(tags) >= 3:
                break
    # final fallback single token
    if len(tags) < 3:
        for fallback in ["general", "misc", "notes"]:
            if len(tags) >= 3:
                break
            if fallback not in tags:
                tags.append(fallback)
    return tags[:5]

def _mock_attributes(title: str, content: str, kind: str, tags: list[str]) -> dict:
    text_low = (title + " " + content).lower()
    mapping = {"note": "note", "pdf": "document", "image": "image", "bookmark": "bookmark"}
    topic = tags[0] if tags else "unknown"
    difficulty = "unknown"
    if "beginner" in text_low:
        difficulty = "beginner"
    elif "advanced" in text_low:
        difficulty = "advanced"
    elif "intermediate" in text_low:
        difficulty = "intermediate"
    diet = "vegan" if "vegan" in tags or "vegan" in text_low else ("vegetarian" if "vegetarian" in tags else "unknown")
    cuisine = "italian" if "italian" in tags else ("indian" if "indian" in tags else "unknown")
    course = "unknown"
    if "dessert" in tags:
        course = "dessert"
    elif "main" in tags:
        course = "main"
    main_ingredient = "unknown"
    for cand in ["chicken", "beef", "pasta", "tomato", "cheese"]:
        if cand in tags:
            main_ingredient = cand
            break
    stack = "unknown"
    language = "unknown"
    if "python" in tags or "python" in text_low:
        language = "python"
        stack = "django" if "django" in text_low else "unknown"
    elif "javascript" in tags:
        language = "javascript"
    return {
        "topic": topic,
        "type": mapping.get(kind, kind),
        "difficulty": difficulty,
        "diet": diet,
        "cuisine": cuisine,
        "course": course,
        "main_ingredient": main_ingredient,
        "stack": stack,
        "language": language,
    }

class MockEmberClient:
    """Deterministic offline client."""
    name = "mock"
    def tag_batch(self, items: list[dict]) -> list[TagResult]:
        out: list[TagResult] = []
        for it in items:
            iid = it.get("item_id") or it.get("id") or ""
            title = it.get("title", "")
            content = it.get("content", "") or it.get("excerpt", "") or ""
            kind = it.get("kind", "note")
            existing = it.get("existing_tags") or it.get("tags") or []
            filename = it.get("filename", "") or it.get("file_name", "") or title
            # images need filename stem
            if kind == "image":
                # use file name if available
                fp = it.get("file_path", "") or ""
                if fp:
                    filename = fp.split("/")[-1]
            tags = _mock_tags(title, content, kind, existing, filename)
            summary = _first_sentence_mock(content if content else title, title)
            attrs = _mock_attributes(title, content, kind, tags)
            out.append(TagResult(item_id=iid, tags=tags, summary=summary, attributes=attrs))
        return out

def normalize_tags_value(value: Any) -> list[str]:
    """Normalize list-value variants from Ember to clean lower tags."""
    if value is None:
        return []
    if isinstance(value, str):
        # split comma/semicolon or pipe
        parts = re.split(r'[,;|]', value)
        out: list[str] = []
        for p in parts:
            p = p.strip().lower()
            if p:
                out.append(p)
        # if string had no delimiters but has spaces, keep as single tag if short?
        # e.g. "side dish" -> one tag
        return out
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for el in value:
            if isinstance(el, str):
                # each string may itself contain comma-separated list
                if ',' in el or ';' in el:
                    out.extend(normalize_tags_value(el))
                else:
                    e = el.strip().lower()
                    if e:
                        out.append(e)
            elif isinstance(el, (list, tuple)):
                out.extend(normalize_tags_value(el))
            elif el is not None:
                e = str(el).strip().lower()
                if e:
                    out.append(e)
        return out
    s = str(value).strip().lower()
    return [s] if s else []

class LiveEmberClient:
    """Live client for Meta Model API (muse-ember-1.0)."""
    name = "live"
    def __init__(self, api_key: str, base_url: str = META_BASE_URL, model: str = META_MODEL,
                 http_post: Callable | None = None, sleep: Callable | None = None,
                 read_timeout: int = 300):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self._http_post = http_post  # for tests: callable(url, headers, payload) -> (status, body:dict)
        self._sleep = sleep or time.sleep
        # Large corpora make Step 2-4 calls generate for a long time; 60s was
        # short enough that slow-but-healthy replies died as read timeouts.
        self.read_timeout = read_timeout

    def _default_post(self, url: str, headers: dict, payload: dict):
        import json as _json
        import urllib.request
        data = _json.dumps(payload).encode()
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.read_timeout) as resp:
                body = resp.read().decode()
                return resp.status, _json.loads(body) if body else {}
        except Exception as e:
            # A read/connect timeout is a transport failure, not an HTTP 500:
            # report it as a timeout (status 0) so callers can say so honestly.
            if isinstance(e, TimeoutError) or "timed out" in str(e).lower() or "timeout" in str(e).lower():
                return 0, {"error": f"Ember request timed out after {self.read_timeout}s", "timeout": True}
            # urllib raises HTTPError for 429/5xx
            status = getattr(e, "code", None) or getattr(e, "status", None) or 500
            try:
                body = e.read().decode() if hasattr(e, "read") else str(e)
                parsed = _json.loads(body) if body else {}
                if not isinstance(parsed, dict):
                    parsed = {"error": body}
            except Exception:
                parsed = {"error": str(e)}
            return int(status), parsed

    def call_llm(self, prompt: str) -> str:
        """Single LLM call with retry on 429/5xx (1s,2s,4s). Returns content string."""
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
        }
        poster = self._http_post or self._default_post
        delays = [1, 2, 4]
        last_status: int | None = None
        last_body: Any = None
        # attempt 0 + 3 retries
        timed_out = False
        for attempt in range(4):
            status, body = poster(url, headers, payload)
            last_status, last_body = status, body
            if status == 200:
                return self._extract_content(body)
            if isinstance(body, dict) and body.get("timeout"):
                timed_out = True
                if attempt < 3:
                    self._sleep(delays[attempt])
                    continue
                else:
                    break
            if status == 429 or (isinstance(status, int) and 500 <= status < 600):
                if attempt < 3:
                    self._sleep(delays[attempt])
                    continue
                else:
                    break
            else:
                break
        if timed_out:
            raise RuntimeError(
                f"Ember request timed out after {self.read_timeout}s (4 attempts). "
                "The corpus may be too large for one call; Step 2c is batched, "
                "so this is most likely a slow Step 1/2a/2b reply.")
        raise RuntimeError(f"Ember API error {last_status}: {last_body}")

    def _extract_content(self, body: dict) -> str:
        try:
            choices = body.get("choices", [])
            if choices:
                msg = choices[0].get("message", {})
                return msg.get("content", "") or ""
            if isinstance(body.get("content"), str):
                return body["content"]
            if isinstance(body.get("text"), str):
                return body["text"]
            return str(body)
        except Exception:
            return str(body)

    def _build_pass1_prompt(self, items: list[dict]) -> str:
        lines = [
            "You are a document tagging assistant. Analyze each document and return a JSON array with one object per item.",
            "For each item, provide item_id, tags (3-5 lowercase keywords), summary (one sentence), and attributes (topic, type, difficulty, diet, cuisine, course, main_ingredient, stack, language). Use \"unknown\" when you cannot tell. Never guess.",
            "Return ONLY valid JSON array. No markdown fences or extra text.",
            "Items:",
        ]
        for it in items:
            iid = it.get("item_id") or it.get("id") or ""
            title = it.get("title", "")
            text = (it.get("content", "") or "")[:2000]
            url = it.get("url", "")
            existing = it.get("existing_tags") or []
            kind = it.get("kind", "")
            lines.append(f'- item_id="{iid}" kind="{kind}" title="{title}" url="{url}" existing_tags={existing}')
            lines.append(f'  text: {text}')
            if kind == "image":
                lines.append(f'  (image file: {it.get("file_path","")})')
        return "\n".join(lines)

    def tag_batch(self, items: list[dict]) -> list[TagResult]:
        prompt = self._build_pass1_prompt(items)
        raw = self.call_llm(prompt)
        parsed = self._parse_tag_batch(raw)
        # normalize tags
        out: list[TagResult] = []
        for entry in parsed:
            iid = entry.get("item_id") or entry.get("id") or ""
            tags = normalize_tags_value(entry.get("tags", []))
            summary = entry.get("summary", "")
            if isinstance(summary, (list, tuple)):
                summary = " ".join([str(x) for x in summary])
            summary = str(summary).strip()
            attrs = entry.get("attributes", {}) or {}
            if not isinstance(attrs, dict):
                attrs = {"topic": str(attrs)}
            # ensure strings
            attrs = {k: (str(v) if not isinstance(v, str) else v) for k, v in attrs.items()}
            out.append(TagResult(item_id=iid, tags=tags, summary=summary, attributes=attrs))
        return out

    def _parse_tag_batch(self, raw: str) -> list[dict]:
        import json as _json
        txt = (raw or "").strip()
        # strip fences
        if txt.startswith("```"):
            # remove first/last lines with ```
            lines = txt.splitlines()
            # drop first line with ```
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            txt = "\n".join(lines).strip()
        # find JSON array
        start = txt.find('[')
        end = txt.rfind(']')
        if start != -1 and end != -1 and end > start:
            txt = txt[start:end+1]
        try:
            data = _json.loads(txt)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and "items" in data:
                return data["items"]
            return [data]
        except Exception:
            return []

    def run_stored_prompt(self, template: str, replacements: dict[str, str]) -> str:
        prompt = template
        for k, v in replacements.items():
            prompt = prompt.replace(k, v)
        return self.call_llm(prompt)

