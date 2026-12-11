"""Fail if any committed notebook still has outputs (they can hold raw loan-level rows), or if its
cell ids are not the sequential "0", "1", ... that the nbstripout filter writes. Random ids (from a
commit made without the filter) make every notebook show as changed on machines that have it."""

import json
import sys
from pathlib import Path

dirty, bad_ids = [], []
for path in sorted(Path("notebooks").glob("*.ipynb")):
    nb = json.loads(path.read_text(encoding="utf-8"))
    cells = nb.get("cells", [])
    if any(c.get("outputs") or c.get("execution_count") for c in cells):
        dirty.append(str(path))
    if [c.get("id") for c in cells] != [str(i) for i in range(len(cells))]:
        bad_ids.append(str(path))

if dirty:
    print("Notebooks with outputs (run nbstripout before committing):", *dirty, sep="\n  ")
if bad_ids:
    print("Notebooks with unnormalised cell ids (run `uvx nbstripout <file>`):", *bad_ids, sep="\n  ")
if dirty or bad_ids:
    sys.exit(1)
print("All notebooks are output-free with sequential cell ids.")
