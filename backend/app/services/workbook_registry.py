"""Calisma kitaplarinin yeri: HyperSheet hangi makinede calisiyorsa o makinenin diski.

Kitap (.hyper) istenen klasorde durur, Excel'deki gibi. Uygulama kitaplari yoluyla tanir;
arayuz ve API kisa bir kimlik (id = yolun ozeti) kullanir.

  * Son acilanlar listesi: ~/.hypersheet/recent.json
  * Gezilebilen klasorler (izinli kokler): ev klasoru + varsayilan kitap klasoru.
    Ev klasoru yerine HYPERSHEET_ROOTS ortam degiskeni verilebilir (os.pathsep ile ayrilmis);
    varsayilan kitap klasoru her zaman izinlidir.
  * Gezgin yalnizca klasorleri ve .hyper dosyalarini gosterir; gizli klasorler gosterilmez.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

STATE_FILE = Path.home() / ".hypersheet" / "recent.json"
MAX_RECENT = 20
MAX_LIST = 2000
SUFFIX = ".hyper"


def workbook_id(path: Path) -> str:
    return hashlib.sha1(str(Path(path).resolve()).encode("utf-8")).hexdigest()[:12]


def allowed_roots(default_dir: Path) -> list[Path]:
    env = os.environ.get("HYPERSHEET_ROOTS", "").strip()
    roots = [Path(p).expanduser() for p in env.split(os.pathsep) if p.strip()] if env else [Path.home()]
    roots.append(default_dir)          # varsayilan kitap klasoru her zaman izinli
    out = []
    for r in roots:
        try:
            rr = r.resolve()
        except OSError:
            continue
        if rr not in out:
            out.append(rr)
    return out


def within_roots(path: Path, roots: list[Path]) -> bool:
    try:
        p = Path(path).resolve()
    except OSError:
        return False
    return any(p == r or p.is_relative_to(r) for r in roots)


# --------------------------------------------------------------------------- son acilanlar

def _load() -> list[dict]:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return [e for e in data.get("recent", []) if isinstance(e, dict) and e.get("path")]
    except (OSError, ValueError):
        return []


def _store(entries: list[dict]) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"recent": entries[:MAX_RECENT]}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STATE_FILE)
    except OSError:
        pass   # son acilanlar listesi yazilamazsa calisma durmasin


def touch(path: Path) -> None:
    """Kitabi son acilanlarin basina koyar."""
    p = str(Path(path).resolve())
    entries = [e for e in _load() if e["path"] != p]
    entries.insert(0, {"path": p, "opened": time.time()})
    _store(entries)


def forget(path: Path) -> None:
    p = str(Path(path).resolve())
    _store([e for e in _load() if e["path"] != p])


def last_folder(default_dir: Path) -> Path:
    for e in _load():
        folder = Path(e["path"]).parent
        if folder.is_dir():
            return folder
    return default_dir


def _entry(path: Path, opened: float | None = None) -> dict:
    st = path.stat()
    return {"id": workbook_id(path), "name": path.stem, "path": str(path), "folder": str(path.parent),
            "size": st.st_size, "modified": st.st_mtime, "opened": opened}


def list_workbooks(default_dir: Path, roots: list[Path]) -> list[dict]:
    """Son acilanlar (once) + varsayilan klasordeki kitaplar."""
    out, seen = [], set()
    for e in _load():
        p = Path(e["path"])
        if p.suffix.lower() == SUFFIX and p.is_file() and within_roots(p, roots):
            item = _entry(p, e.get("opened"))
            if item["id"] not in seen:
                seen.add(item["id"])
                out.append(item)
    if default_dir.is_dir():
        rest = []
        for p in default_dir.glob(f"*{SUFFIX}"):
            item = _entry(p.resolve())
            if item["id"] not in seen:
                seen.add(item["id"])
                rest.append(item)
        out += sorted(rest, key=lambda x: x["modified"], reverse=True)
    return out


def find(key: str, default_dir: Path, roots: list[Path]) -> Path | None:
    """id -> yol (son acilanlar ve varsayilan klasor icinde)."""
    if len(key) != 12 or any(c not in "0123456789abcdef" for c in key):
        return None
    for item in list_workbooks(default_dir, roots):
        if item["id"] == key:
            return Path(item["path"])
    return None


# --------------------------------------------------------------------------- gezgin

def browse(path: Path, roots: list[Path]) -> dict:
    path = path.resolve()
    dirs, files = [], []
    try:
        children = sorted(path.iterdir(), key=lambda p: p.name.lower())
    except PermissionError:
        children = []
    for child in children[:MAX_LIST]:
        if child.name.startswith("."):
            continue
        try:
            if child.is_dir():
                dirs.append({"name": child.name, "path": str(child)})
            elif child.suffix.lower() == SUFFIX and child.is_file():
                st = child.stat()
                files.append({"name": child.stem, "path": str(child), "size": st.st_size,
                              "modified": st.st_mtime, "id": workbook_id(child)})
        except OSError:
            continue
    parent = path.parent if path.parent != path and within_roots(path.parent, roots) else None
    return {
        "path": str(path),
        "parent": str(parent) if parent else None,
        "roots": [{"name": str(r), "path": str(r)} for r in roots],
        "dirs": dirs,
        "files": files,
    }
