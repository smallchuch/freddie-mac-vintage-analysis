"""Make the ``freddie`` package importable when it is not installed.

Locally ``uv run`` installs the project, so this does nothing. A host that only installs the
dependencies (e.g. Streamlit Community Cloud) runs app.py straight from the repo, so ``src/`` is
added to the import path here. Import this module first in app.py.
"""
import importlib.util
import sys
from pathlib import Path

if importlib.util.find_spec("freddie") is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
