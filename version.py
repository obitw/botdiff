"""Version du bot, écrite dans le fichier VERSION par le déploiement (voir .github/scripts/release.py)."""

from __future__ import annotations

from pathlib import Path

VERSION_FILE = Path(__file__).with_name("VERSION")
DEV = "dev"


def read_version(path: Path = VERSION_FILE) -> str:
    """« 1.4.2 », ou « dev » hors déploiement (pas de fichier VERSION)."""
    try:
        return path.read_text().strip() or DEV
    except OSError:
        return DEV
