#!/usr/bin/env python3
"""芽空间公网站每日备份：SQLite 热备，保留 14 份。"""
import os, sqlite3, time
DATA = os.environ.get("SPACE_DATA_DIR", "/srv/ya-space-data")
out_dir = os.path.join(DATA, "backups"); os.makedirs(out_dir, exist_ok=True)
stamp = time.strftime("%Y%m%d-%H%M%S")
src = sqlite3.connect(os.path.join(DATA, "space.db"))
dst = sqlite3.connect(os.path.join(out_dir, f"space-{stamp}.db"))
src.backup(dst); dst.close(); src.close()
files = sorted(f for f in os.listdir(out_dir) if f.startswith("space-"))
for f in files[:-14]: os.remove(os.path.join(out_dir, f))
print("backup ok", stamp)
