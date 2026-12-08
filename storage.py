"""Place occupée par le bot sur le disque, publiée dans les logs (ligne STORAGE {json}).

Le moniteur lit cette ligne pour suivre la croissance de la base et du cache, et l'espace
libre du disque, sans accès au volume du bot.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

# Fichiers SQLite : la base et ses fichiers WAL / SHM comptent ensemble.
DATABASES = ("botdiff.db", "cache.db")


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _sqlite_size(path: Path) -> int:
    return sum(_file_size(path.with_name(path.name + suffix)) for suffix in ("", "-wal", "-shm"))


def _dir_size(path: Path) -> int:
    total = 0
    for root, _, files in os.walk(path):
        total += sum(_file_size(Path(root) / f) for f in files)
    return total


def storage_report(data_dir: Path) -> dict[str, Any]:
    """Taille de chaque élément du dossier de données (octets) et espace du disque qui le contient."""
    files = {name: _sqlite_size(data_dir / name) for name in DATABASES if (data_dir / name).exists()}
    known = {data_dir / n for name in files for n in (name, name + "-wal", name + "-shm")}
    for child in sorted(data_dir.iterdir()) if data_dir.is_dir() else []:
        if child.is_dir():
            files[child.name + "/"] = _dir_size(child)
        elif child not in known:
            files["autres"] = files.get("autres", 0) + _file_size(child)
    usage = shutil.disk_usage(data_dir)
    return {"files": files, "disk_total": usage.total, "disk_free": usage.free}
