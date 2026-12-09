"""Fail if any committed notebook still has outputs (they can hold raw loan-level rows)."""

import json
import sys
from pathlib import Path

dirty = []
for path in sorted(Path("notebooks").glob("*.ipynb")):
    nb = json.loads(path.read_text(encoding="utf-8"))
    if any(c.get("outputs") or c.get("execution_count") for c in nb.get("cells", [])):
        dirty.append(str(path))

if dirty:
    print("Notebooks with outputs (run nbstripout before committing):", *dirty, sep="\n  ")
    sys.exit(1)
print("All notebooks are output-free.")
