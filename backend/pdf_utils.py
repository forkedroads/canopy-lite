"""Local PDF text extraction."""
from __future__ import annotations
from pathlib import Path

def extract_pdf_text(path: Path, max_pages: int = 10) -> str:
    try:
        from pypdf import PdfReader
    except Exception:
        return ""
    try:
        reader = PdfReader(str(path))
        pages = reader.pages[:max_pages]
        parts: list[str] = []
        for pg in pages:
            try:
                t = pg.extract_text() or ""
            except Exception:
                t = ""
            if t:
                parts.append(t)
        return "\n".join(parts)
    except Exception:
        return ""
