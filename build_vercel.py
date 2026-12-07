from __future__ import annotations

from pathlib import Path
import shutil

PROJECT_ROOT = Path(__file__).resolve().parent
PUBLIC_DIR = PROJECT_ROOT / "public"

for source, destination in [
    (PROJECT_ROOT / "Frontend" / "css", PUBLIC_DIR / "static" / "css"),
    (PROJECT_ROOT / "Frontend" / "js", PUBLIC_DIR / "static" / "js"),
    (PROJECT_ROOT / "Frontend" / "assets", PUBLIC_DIR / "static" / "assets"),
    (PROJECT_ROOT / "Assets", PUBLIC_DIR / "Assets"),
]:
    if source.is_dir():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination, dirs_exist_ok=True)
