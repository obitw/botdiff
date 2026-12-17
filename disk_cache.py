"""Cache disque des données Riot qui ne changent pas (ou peu), gardé entre les redémarrages.

Fichier SQLite à part (cache.db), pour que la sauvegarde quotidienne de botdiff.db envoyée sur
Discord reste petite : tout ce qui est ici peut être perdu sans dommage, il sera retéléchargé.

  • matches   – détail brut de chaque partie terminée (JSON compressé) : une partie ne change plus
  • riot_ids  – Riot ID tapé → PUUID et nom exact, pour éviter un appel Account-V1 à chaque commande sur un joueur
  • kv        – valeurs avec date d'expiration (moyennes lolalytics…)

Le fichier peut être supprimé à tout moment : il est recréé vide au démarrage.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
import zlib
from pathlib import Path
from typing import Any

from models import PlayerRef, riot_key

logger = logging.getLogger("botdiff.disk_cache")

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
    match_id TEXT PRIMARY KEY,
    data     BLOB NOT NULL,
    saved_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS riot_ids (
    riot_key  TEXT PRIMARY KEY,   -- models.riot_key
    puuid     TEXT NOT NULL,
    game_name TEXT NOT NULL,      -- nom et tag exacts, tels que Riot les donne
    tag_line  TEXT NOT NULL,
    saved_at  REAL NOT NULL
);
DROP TABLE IF EXISTS accounts;    -- ancienne version, sans le nom exact
CREATE TABLE IF NOT EXISTS kv (
    key        TEXT PRIMARY KEY,
    data       BLOB NOT NULL,
    expires_at REAL NOT NULL
);
"""


def _pack(value: Any) -> bytes:
    return zlib.compress(json.dumps(value, separators=(",", ":")).encode(), 6)


def _unpack(blob: bytes) -> Any:
    return json.loads(zlib.decompress(blob))


class DiskCache:
    """Accès synchrone (requêtes de quelques millisecondes, sur un fichier local en WAL)."""

    def __init__(self, path: Path | str) -> None:
        path = Path(path)
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = self._open(path)
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _open(path: Path) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(str(path))
            conn.executescript(SCHEMA)
        except sqlite3.DatabaseError:
            # Fichier abîmé : c'est un cache, on repart de zéro plutôt que d'empêcher le démarrage.
            logger.warning("Cache disque illisible (%s) : recréé vide.", path)
            path.unlink(missing_ok=True)
            conn = sqlite3.connect(str(path))
            conn.executescript(SCHEMA)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    def close(self) -> None:
        self.conn.close()

    def _safe(self, default: Any, fn: Any, *args: Any) -> Any:
        """Une erreur du cache ne doit jamais casser une commande : on fait comme s'il était vide."""
        try:
            return fn(*args)
        except (sqlite3.Error, zlib.error, ValueError) as exc:
            logger.warning("Cache disque : %s", exc)
            return default

    # ── Parties ─────────────────────────────────────────────
    def get_match(self, match_id: str) -> dict[str, Any] | None:
        def read() -> dict[str, Any] | None:
            row = self.conn.execute("SELECT data FROM matches WHERE match_id = ?", (match_id,)).fetchone()
            return _unpack(row[0]) if row else None

        data = self._safe(None, read)
        if data is None:
            self.misses += 1
        else:
            self.hits += 1
        return data

    def put_match(self, match_id: str, data: dict[str, Any]) -> None:
        def write() -> None:
            with self.conn:
                self.conn.execute(
                    "INSERT OR REPLACE INTO matches (match_id, data, saved_at) VALUES (?, ?, ?)",
                    (match_id, _pack(data), time.time()),
                )

        self._safe(None, write)

    def prune_matches(self, before: float) -> int:
        """Supprime les parties téléchargées avant cet instant ; renvoie leur nombre."""

        def purge() -> int:
            with self.conn:
                return self.conn.execute("DELETE FROM matches WHERE saved_at < ?", (before,)).rowcount

        return self._safe(0, purge)

    def match_count(self) -> int:
        return self._safe(0, lambda: self.conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0])

    # ── Comptes ─────────────────────────────────────────────
    def get_player(self, game_name: str, tag_line: str, max_age: float) -> PlayerRef | None:
        def read() -> PlayerRef | None:
            row = self.conn.execute(
                "SELECT game_name, tag_line, puuid FROM riot_ids WHERE riot_key = ? AND saved_at > ?",
                (riot_key(game_name, tag_line), time.time() - max_age),
            ).fetchone()
            return PlayerRef(*row) if row else None

        return self._safe(None, read)

    def put_player(self, game_name: str, tag_line: str, player: PlayerRef) -> None:
        """`game_name` et `tag_line` : ce qui a été tapé ; `player` : le compte trouvé par Riot."""

        def write() -> None:
            with self.conn:
                self.conn.execute(
                    "INSERT OR REPLACE INTO riot_ids (riot_key, puuid, game_name, tag_line, saved_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (riot_key(game_name, tag_line), player.puuid, player.riot_id, player.tag, time.time()),
                )

        self._safe(None, write)

    # ── Changement de clé Riot (voir key_change.py) ─────────
    def any_puuid(self) -> str | None:
        """Un PUUID du cache, pour vérifier que la clé actuelle le reconnaît."""

        def read() -> str | None:
            row = self.conn.execute("SELECT puuid FROM riot_ids LIMIT 1").fetchone()
            return row[0] if row else None

        return self._safe(None, read)

    def forget_accounts(self) -> bool:
        def purge() -> bool:
            with self.conn:
                self.conn.execute("DELETE FROM riot_ids")
            return True

        return self._safe(False, purge)

    def forget_riot_data(self) -> bool:
        """Oublie tout ce qui contient des PUUID : comptes, serveurs de jeu et parties (celles de tous leurs
        joueurs). Les moyennes lolalytics restent. False si le cache n'a pas pu être vidé."""

        def purge() -> bool:
            with self.conn:
                self.conn.execute("DELETE FROM matches")
                self.conn.execute("DELETE FROM riot_ids")
                self.conn.execute("DELETE FROM kv WHERE key LIKE 'platform:%'")
            return True

        return self._safe(False, purge)

    # ── Valeurs avec expiration ─────────────────────────────
    def get(self, key: str) -> Any:
        def read() -> Any:
            row = self.conn.execute(
                "SELECT data FROM kv WHERE key = ? AND expires_at > ?", (key, time.time())
            ).fetchone()
            return _unpack(row[0]) if row else None

        return self._safe(None, read)

    def put(self, key: str, value: Any, ttl: float) -> None:
        def write() -> None:
            with self.conn:
                self.conn.execute(
                    "INSERT OR REPLACE INTO kv (key, data, expires_at) VALUES (?, ?, ?)",
                    (key, _pack(value), time.time() + ttl),
                )

        self._safe(None, write)

    def prune_expired(self) -> None:
        def purge() -> None:
            with self.conn:
                self.conn.execute("DELETE FROM kv WHERE expires_at <= ?", (time.time(),))

        self._safe(None, purge)
