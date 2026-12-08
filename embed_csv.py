#!/usr/bin/env python3
"""
Rebuild dashboard.html with the latest CSV data inlined,
so the file is fully self-contained (hostable on Google Sites, OneDrive, etc).
"""
import re
from pathlib import Path

DIR = Path(__file__).parent
CSV = DIR / "marketing_kpis.csv"
HTML_FILES = [DIR / name for name in ("dashboard.html", "index.html")]

csv_text = CSV.read_text().strip()

for path in HTML_FILES:
    if not path.exists():
        continue
    html, count = re.subn(
        r"(const CSV_RAW = `).*?(`)",
        lambda m: m.group(1) + csv_text + m.group(2),
        path.read_text(),
        flags=re.DOTALL,
    )
    if count != 1:
        raise ValueError(f"Expected one CSV_RAW block in {path}")
    path.write_text(html)
    print(f"✅ Embedded {len(csv_text.splitlines())-1} data rows into {path.name}")
