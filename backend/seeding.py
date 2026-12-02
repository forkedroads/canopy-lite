"""Seed prompt templates into SQLite from prompts.md."""
from __future__ import annotations
import re
from pathlib import Path

def find_prompts_file() -> Path | None:
    cwd = Path.cwd()
    here = Path(__file__).resolve()
    candidates = [
        cwd / "prompts.md",
        cwd / "docs" / "prompts.md",
        cwd / "prompts_revised.md",
        cwd / "docs" / "prompts_revised.md",
        here.parent.parent / "prompts.md",
        here.parent.parent / "docs" / "prompts.md",
        here.parent / "prompts.md",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None

def parse_prompts_markdown(text: str) -> dict[str, str]:
    """Extract 2a/2b/2c templates from prompts.md body."""
    # Split on headings "## Prompt for 2a", etc. Keep trailing --- separators stripped.
    # The file has sections: ## Prompt for 2a, ## Prompt for 2b, ## Prompt for 2c
    parts = re.split(r'^##\s*Prompt for\s*(2a|2b|2c)\b.*$', text, flags=re.MULTILINE)
    out: dict[str, str] = {}
    # parts[0] is preamble, then id, body, id, body...
    for i in range(1, len(parts), 2):
        pid = parts[i]
        body = parts[i+1] if i+1 < len(parts) else ""
        # body runs until next "---" separator line on its own or end.
        # prompts.md uses "---" between sections and at end of example JSON? Actually template includes '---' separators? The JSON example contains ---? No, separators are lines "---" separating prompts.
        # Split body on "\n---\n" ?
        # Body after heading includes prompt text until the trailing "---" line that precedes next heading.
        # Remove trailing separator: split on line that is exactly "---"
        lines = body.splitlines()
        # Find trailing "---" line: take up to that
        trimmed: list[str] = []
        for ln in lines:
            if ln.strip() == "---":
                break
            trimmed.append(ln)
        body_clean = "\n".join(trimmed).strip()
        out[pid] = body_clean
    return out

# Fallback embedded copy is avoided when file exists. When missing, seeding will fail with clear message
# rather than silent drift. The file at repo root is the source of truth.
def seed_prompts(store) -> dict[str, str]:
    f = find_prompts_file()
    if f is None:
        raise RuntimeError("prompts.md not found for seeding. Expected prompts.md at repo root or docs/prompts.md.")
    text = f.read_text(encoding='utf-8')
    parsed = parse_prompts_markdown(text)
    if set(parsed.keys()) != {"2a", "2b", "2c"}:
        raise RuntimeError(f"Could not parse prompts.md sections 2a/2b/2c, got {sorted(parsed.keys())}")
    for pid, tmpl in parsed.items():
        # only seed if missing, so DB copy stays source of truth after first run
        existing = store.get_prompt(pid)
        if existing is None:
            store.set_prompt(pid, tmpl)
    return parsed
