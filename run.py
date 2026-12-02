"""Start Canopy: python run.py -> http://127.0.0.1:8000"""
from __future__ import annotations
import os
import sys
from pathlib import Path

# ensure project root on path
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def _key_present() -> bool:
    for k in ("META_API_KEY", "EMBER_API_KEY", "META_EMBER_API_KEY"):
        if os.environ.get(k, "").strip():
            return True
    return False

def main():
    mode = (os.environ.get("EMBER_MODE") or "mock").strip().lower()
    if mode not in ("mock", "live"):
        mode = "mock"
    if mode == "live" and not _key_present():
        print(
            "Canopy cannot start in live mode: no API key found. "
            "Set META_API_KEY (or EMBER_API_KEY) in the environment, or run with EMBER_MODE=mock. "
            "Starting in live mode without a key is not allowed because it would silently fall back to mock.",
            file=sys.stderr,
        )
        sys.exit(1)
    host = os.environ.get("CANOPY_HOST", "127.0.0.1")
    port = int(os.environ.get("CANOPY_PORT", "8000"))
    import uvicorn
    print(f"Canopy starting in {mode} mode at http://{host}:{port}")
    uvicorn.run("backend.app:app", host=host, port=port, reload=False)

if __name__ == "__main__":
    main()
