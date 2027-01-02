"""Couche de persistance SQLite pour BotDiff.

Tables :
  • tracked_players  – joueurs suivis (riot_id, tag, puuid, guild, dernier match, streak, rang, LP, membre Discord lié)
  • config           – paramètres par serveur (salon d'alerte)
  • match_results    – résultat et stats de chaque partie détectée (classement et awards de la semaine)
  • guild_settings   – langue de chaque serveur
  • guild_options    – réglages oui/non de chaque serveur (/settings), seulement ceux qui ont été changés
  • goals            – objectif de rang de chaque compte suivi (voir goals.py)
  • live_alerts      – alertes de début de partie, auxquelles l'alerte de fin répond
  • predictions      – pronos des membres sur les parties en cours (voir predictions.py)
  • panels           – panneau de chaque serveur : salon et message (/setup_panel, voir panel.py)
  • lp_history       – LP de chaque compte après ses classées Solo/Duo (courbe de /profile, voir lp_history.py) ;
                       season_start : premier point d'une nouvelle saison, la courbe repart de là
  • year_games       – parties de l'année de chaque compte, pour /recap (voir year_history.py) ; year_pending :
                       celles à récupérer, year_listed : comptes dont la liste des parties est complète
  • season_ranks     – rang final de chaque compte à la fin d'une saison (voir seasons.py)

tracked_players.session_recap_at : fin de la dernière partie prise en compte par les récaps
de session (voir sessions.py) ; match_results.duration sert à découper les sessions.
tracked_players.live_game_id : dernière partie en cours annoncée (alerte « en game »).

Le schéma est versionné avec PRAGMA user_version (voir MIGRATIONS).
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from i18n import DEFAULT_LANGUAGE
from lp_history import LpPoint
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO, Match, PlayerRef, riot_key
from predictions import SettledVote, settle
from ranks import Rank
from sessions import SessionGame
from year_recap import YearGame

DATA_DIR = Path(os.getenv("BOTDIFF_DATA_DIR", "/app/data"))
DB_PATH = DATA_DIR / "botdiff.db"

# Réglages oui/non d'un serveur (/settings) et leur valeur tant que personne n'y a touché.
GUILD_OPTIONS: dict[str, bool] = {
    "managers_only": False,  # /add et /remove réservés à « Gérer le serveur »
    "daily_lp": True,  # bilan LP du jour, posté après minuit
    "live_alerts": True,  # alerte quand un joueur suivi lance une partie
    "predictions": True,  # boutons de prono sous cette alerte
}


@dataclass
class TrackedPlayer:
    riot_id: str
    tag: str
    puuid: str
    guild_id: int
    last_match_id: str | None
    streak: int = 0
    solo_tier: str | None = None
    solo_rank: str | None = None
    solo_lp: int | None = None
    discord_id: int | None = None  # membre Discord lié au compte
    live_game_id: int | None = None  # dernière partie en cours annoncée
    flex_tier: str | None = None
    flex_rank: str | None = None
    flex_lp: int | None = None

    @property
    def ref(self) -> PlayerRef:
        return PlayerRef(self.riot_id, self.tag, self.puuid, self.discord_id)


@dataclass(frozen=True)
class PlayerResults:
    """Parties jouées et gagnées par un joueur suivi sur une période."""

    riot_id: str
    tag: str
    puuid: str
    games: int
    wins: int

    @property
    def ref(self) -> PlayerRef:
        return PlayerRef(self.riot_id, self.tag, self.puuid)

    @property
    def losses(self) -> int:
        return self.games - self.wins

    @property
    def winrate(self) -> float:
        return self.wins / self.games if self.games else 0.0


@dataclass(frozen=True)
class GameStats:
    """Stats d'un joueur dans une partie, gardées pour les awards de la semaine."""

    kills: int
    deaths: int
    assists: int
    vision: int
    champion: str
    team_id: int


@dataclass(frozen=True)
class PlayedGame:
    """Une partie d'un joueur suivi (stats à None pour les parties enregistrées avant les awards)."""

    riot_id: str
    tag: str
    puuid: str
    match_id: str
    win: bool
    kills: int | None
    deaths: int | None
    assists: int | None
    vision: int | None
    champion: str | None
    team_id: int | None
    lp_delta: int | None
    queue_id: int | None = None

    @property
    def ref(self) -> PlayerRef:
        return PlayerRef(self.riot_id, self.tag, self.puuid)

    @property
    def has_stats(self) -> bool:
        return self.kills is not None


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _migration_1_initial(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tracked_players (
            riot_id       TEXT    NOT NULL,
            tag           TEXT    NOT NULL,
            puuid         TEXT    NOT NULL,
            guild_id      INTEGER NOT NULL,
            last_match_id TEXT,
            PRIMARY KEY (puuid, guild_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS config (
            guild_id   INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL
        )
        """
    )


def _migration_2_streak_and_rank(conn: sqlite3.Connection) -> None:
    # Les anciennes bases (avant le versionnage) peuvent déjà avoir certaines colonnes.
    existing = _columns(conn, "tracked_players")
    for name, ddl in (
        ("streak", "INTEGER DEFAULT 0"),
        ("solo_tier", "TEXT"),
        ("solo_rank", "TEXT"),
    ):
        if name not in existing:
            conn.execute(f"ALTER TABLE tracked_players ADD COLUMN {name} {ddl}")


def _migration_3_match_results(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS match_results (
            puuid    TEXT    NOT NULL,
            guild_id INTEGER NOT NULL,
            match_id TEXT    NOT NULL,
            win      INTEGER NOT NULL,
            ended_at INTEGER NOT NULL,
            PRIMARY KEY (guild_id, puuid, match_id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_match_results_ended_at ON match_results (guild_id, ended_at)"
    )


def _migration_4_solo_lp(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE tracked_players ADD COLUMN solo_lp INTEGER")


def _migration_5_discord_link(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE tracked_players ADD COLUMN discord_id INTEGER")


def _migration_6_guild_settings(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS guild_settings (
            guild_id INTEGER PRIMARY KEY,
            language TEXT    NOT NULL
        )
        """
    )


def _migration_7_goals(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS goals (
            puuid            TEXT    NOT NULL,
            guild_id         INTEGER NOT NULL,
            target_tier      TEXT    NOT NULL,
            target_division  TEXT    NOT NULL,
            start_lp         INTEGER,
            last_lp          INTEGER,
            deadline         TEXT,
            created_at       INTEGER NOT NULL,
            last_played_at   INTEGER NOT NULL,
            status           TEXT    NOT NULL DEFAULT 'active',
            achieved_at      INTEGER,
            close_alert_sent INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, puuid)
        )
        """
    )


def _migration_8_match_stats(conn: sqlite3.Connection) -> None:
    for name, ddl in (
        ("kills", "INTEGER"),
        ("deaths", "INTEGER"),
        ("assists", "INTEGER"),
        ("vision", "INTEGER"),
        ("champion", "TEXT"),
        ("team_id", "INTEGER"),
        ("lp_delta", "INTEGER"),
    ):
        conn.execute(f"ALTER TABLE match_results ADD COLUMN {name} {ddl}")


def _migration_9_sessions(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE match_results ADD COLUMN duration INTEGER")
    conn.execute("ALTER TABLE tracked_players ADD COLUMN session_recap_at INTEGER")


def _migration_10_live_game(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE tracked_players ADD COLUMN live_game_id INTEGER")


def _migration_11_flex_and_queue(conn: sqlite3.Connection) -> None:
    for name, ddl in (("flex_tier", "TEXT"), ("flex_rank", "TEXT"), ("flex_lp", "INTEGER")):
        conn.execute(f"ALTER TABLE tracked_players ADD COLUMN {name} {ddl}")
    # File de chaque partie (NULL pour les parties enregistrées avant) : récaps de session en classée.
    conn.execute("ALTER TABLE match_results ADD COLUMN queue_id INTEGER")


def _migration_12_lp_history(conn: sqlite3.Connection) -> None:
    # Par compte et non par serveur : les LP sont les mêmes partout.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lp_history (
            puuid       TEXT    NOT NULL,
            queue_id    INTEGER NOT NULL,
            recorded_at INTEGER NOT NULL,
            total_lp    INTEGER NOT NULL,
            PRIMARY KEY (puuid, queue_id, recorded_at)
        )
        """
    )
    now = int(time.time())
    insert = "INSERT OR IGNORE INTO lp_history (puuid, queue_id, recorded_at, total_lp) VALUES (?, ?, ?, ?)"

    # Solo/Duo : le passé se reconstitue depuis le rang actuel, en remontant les LP de chaque partie.
    # Un compte suivi sur plusieurs serveurs : celui qui connaît le plus de parties.
    best: dict[str, list[tuple[int, int]]] = {}
    for puuid, guild_id, tier, division, lp in conn.execute(
        "SELECT puuid, guild_id, solo_tier, solo_rank, solo_lp FROM tracked_players"
        " WHERE solo_tier IS NOT NULL AND solo_rank IS NOT NULL AND solo_lp IS NOT NULL"
    ).fetchall():
        total = Rank(tier, division, lp).total_lp
        games = conn.execute(
            "SELECT ended_at, lp_delta, COALESCE(duration, 1800) FROM match_results"
            " WHERE puuid = ? AND guild_id = ? AND lp_delta IS NOT NULL AND COALESCE(queue_id, ?) = ?"
            " ORDER BY ended_at DESC",
            (puuid, guild_id, QUEUE_RANKED_SOLO, QUEUE_RANKED_SOLO),
        ).fetchall()
        points = []
        for ended_at, delta, _ in games:
            points.append((ended_at, total))
            total -= delta
        if games:
            points.append((games[-1][0] - games[-1][2], total))  # avant la première partie connue
        else:
            points.append((now, total))
        if len(points) > len(best.get(puuid, [])):
            best[puuid] = points
    for puuid, points in best.items():
        conn.executemany(insert, [(puuid, QUEUE_RANKED_SOLO, at, max(total, 0)) for at, total in points])

    # Flex : les LP par partie n'étaient pas gardés, la courbe commence au rang actuel.
    for puuid, tier, division, lp in conn.execute(
        "SELECT puuid, flex_tier, flex_rank, flex_lp FROM tracked_players"
        " WHERE flex_tier IS NOT NULL AND flex_rank IS NOT NULL AND flex_lp IS NOT NULL"
    ).fetchall():
        conn.execute(insert, (puuid, QUEUE_RANKED_FLEX, now, Rank(tier, division, lp).total_lp))


def _migration_13_keep_french(conn: sqlite3.Connection) -> None:
    # Un serveur sans langue enregistrée suit maintenant la langue Discord de chacun : ceux qui étaient
    # déjà configurés, en français par défaut jusqu'ici, y restent.
    conn.execute(
        "INSERT OR IGNORE INTO guild_settings (guild_id, language) SELECT guild_id, 'fr' FROM config"
    )


def _migration_14_guild_options(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS guild_options (
            guild_id INTEGER NOT NULL,
            name     TEXT    NOT NULL,
            value    INTEGER NOT NULL,
            PRIMARY KEY (guild_id, name)
        )
        """
    )


def _migration_15_key_change(conn: sqlite3.Connection) -> None:
    # Changement de clé Riot (voir key_change.py) : joueurs dont le PUUID reste à remplacer, et anciens
    # PUUID, encore présents dans les boutons des messages déjà envoyés.
    conn.execute("CREATE TABLE IF NOT EXISTS stale_puuids (puuid TEXT PRIMARY KEY, reason TEXT)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS puuid_aliases (old_puuid TEXT PRIMARY KEY, current_puuid TEXT NOT NULL)"
    )


def _migration_16_unused(conn: sqlite3.Connection) -> None:
    # Tables de la suppression automatique (v1.13.0), retirée depuis : plus utilisées. La migration reste,
    # car des bases sont déjà en version 16 : sans elle, la prochaine migration y serait sautée.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS left_guilds (guild_id INTEGER PRIMARY KEY, left_at INTEGER NOT NULL)"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS backup_messages (message_id INTEGER PRIMARY KEY)")


def _migration_17_live_alerts(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS live_alerts (
            guild_id   INTEGER NOT NULL,
            game_id    INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            sent_at    INTEGER NOT NULL,
            PRIMARY KEY (guild_id, game_id)
        )
        """
    )


def _migration_18_predictions(conn: sqlite3.Connection) -> None:
    # `is_right` vide : partie pas encore finie. `ended` : plus de vote possible.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS predictions (
            guild_id INTEGER NOT NULL,
            game_id  INTEGER NOT NULL,
            user_id  INTEGER NOT NULL,
            team_id  INTEGER NOT NULL,
            voted_at INTEGER NOT NULL,
            is_right INTEGER,
            points   INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, game_id, user_id)
        )
        """
    )
    if "ended" not in _columns(conn, "live_alerts"):
        conn.execute("ALTER TABLE live_alerts ADD COLUMN ended INTEGER NOT NULL DEFAULT 0")


def _migration_19_panels(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS panels (
            guild_id   INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL
        )
        """
    )


def _migration_20_seasons(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS season_ranks (
            season   TEXT    NOT NULL,
            puuid    TEXT    NOT NULL,
            queue_id INTEGER NOT NULL,
            tier     TEXT    NOT NULL,
            division TEXT    NOT NULL,
            lp       INTEGER,
            games    INTEGER,
            saved_at INTEGER NOT NULL,
            PRIMARY KEY (season, puuid, queue_id)
        )
        """
    )
    conn.execute("ALTER TABLE lp_history ADD COLUMN season_start INTEGER NOT NULL DEFAULT 0")


def _migration_21_year_history(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS year_games (
            puuid    TEXT    NOT NULL,
            match_id TEXT    NOT NULL,
            win      INTEGER NOT NULL,
            deaths   INTEGER NOT NULL,
            pentas   INTEGER NOT NULL,
            champion TEXT    NOT NULL,
            team_id  INTEGER NOT NULL,
            duration INTEGER NOT NULL,
            ended_at INTEGER NOT NULL,
            PRIMARY KEY (puuid, match_id)
        ) WITHOUT ROWID
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS year_pending (
            puuid    TEXT    NOT NULL,
            match_id TEXT    NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (match_id, puuid)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_year_pending_attempts ON year_pending (attempts)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS year_listed (puuid TEXT, year INTEGER, PRIMARY KEY (puuid, year))"
    )


# L'index + 1 de chaque migration est la version de schéma qu'elle produit.
MIGRATIONS: list[Callable[[sqlite3.Connection], None]] = [
    _migration_1_initial,
    _migration_2_streak_and_rank,
    _migration_3_match_results,
    _migration_4_solo_lp,
    _migration_5_discord_link,
    _migration_6_guild_settings,
    _migration_7_goals,
    _migration_8_match_stats,
    _migration_9_sessions,
    _migration_10_live_game,
    _migration_11_flex_and_queue,
    _migration_12_lp_history,
    _migration_13_keep_french,
    _migration_14_guild_options,
    _migration_15_key_change,
    _migration_16_unused,
    _migration_17_live_alerts,
    _migration_18_predictions,
    _migration_19_panels,
    _migration_20_seasons,
    _migration_21_year_history,
]

LIVE_ALERT_KEPT_S = 24 * 3600  # une partie est finie bien avant

# Tables à mettre à jour quand un PUUID change (un test vérifie qu'il n'en manque pas).
PUUID_TABLES = (
    "tracked_players",
    "match_results",
    "lp_history",
    "season_ranks",
    "year_games",
    "year_pending",
    "year_listed",
    "goals",
)

_GOAL_COLUMNS = (
    "puuid, guild_id, target_tier, target_division, start_lp, last_lp, deadline,"
    " created_at, last_played_at, status, achieved_at, close_alert_sent"
)
_GOAL_UPDATABLE = {"start_lp", "last_lp", "last_played_at", "status", "achieved_at", "close_alert_sent"}

_PLAYER_COLUMNS = (
    "riot_id, tag, puuid, guild_id, last_match_id, streak, solo_tier, solo_rank, solo_lp, discord_id,"
    " live_game_id, flex_tier, flex_rank, flex_lp"
)


class Database:
    """Interface synchrone vers SQLite (les requêtes sont très courtes)."""

    def __init__(self, path: Path | str = DB_PATH) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        # Comparaison des pseudos dans les requêtes, la même qu'en Python (casse des accents, espaces).
        self.conn.create_function("riot_key", 2, riot_key, deterministic=True)
        # Attend jusqu'à 5 s qu'un verrou se libère au lieu d'échouer aussitôt (« database is locked »)
        self.conn.execute("PRAGMA busy_timeout = 5000")
        if str(path) != ":memory:":
            # WAL : les lectures ne sont plus bloquées par les écritures (ni par la sauvegarde quotidienne).
            # Les écritures récentes vivent dans botdiff.db-wal, à côté de la base ; la sauvegarde passe par
            # l'API backup de SQLite et les inclut. NORMAL est le réglage recommandé avec WAL.
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA synchronous = NORMAL")
        self._migrate()

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        for target, migration in enumerate(MIGRATIONS, start=1):
            if version < target:
                with self.conn:
                    migration(self.conn)
                    self.conn.execute(f"PRAGMA user_version = {target}")

    @property
    def schema_version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    # ── Joueurs ─────────────────────────────────────────────
    def add_player(self, riot_id: str, tag: str, puuid: str, guild_id: int) -> bool:
        """Ajoute un joueur. Renvoie False s'il était déjà suivi sur ce serveur."""
        try:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO tracked_players (riot_id, tag, puuid, guild_id) VALUES (?, ?, ?, ?)",
                    (riot_id, tag, puuid, guild_id),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def remove_player(self, riot_id: str, tag: str, guild_id: int) -> bool:
        """Retire un joueur (voir find_player), ses résultats et son objectif. False s'il n'existait pas."""
        player = self.find_player(riot_id, tag, guild_id)
        if player is None:
            return False
        with self.conn:
            for table in ("match_results", "goals", "tracked_players"):
                self.conn.execute(
                    f"DELETE FROM {table} WHERE guild_id=? AND puuid=?", (guild_id, player.puuid)
                )
            # LP communs à tous les serveurs : effacés quand plus aucun ne suit le compte.
            for table, column in (
                ("lp_history", "puuid"),
                ("season_ranks", "puuid"),
                ("year_games", "puuid"),
                ("year_pending", "puuid"),
                ("year_listed", "puuid"),
                ("stale_puuids", "puuid"),
                ("puuid_aliases", "current_puuid"),
            ):
                self.conn.execute(
                    f"DELETE FROM {table} WHERE {column} NOT IN (SELECT puuid FROM tracked_players)"
                )
        return True

    def list_players(self, guild_id: int) -> list[TrackedPlayer]:
        rows = self.conn.execute(
            f"SELECT {_PLAYER_COLUMNS} FROM tracked_players WHERE guild_id=? ORDER BY rowid",
            (guild_id,),
        ).fetchall()
        return [TrackedPlayer(**dict(r)) for r in rows]

    def find_player(self, riot_id: str, tag: str, guild_id: int) -> TrackedPlayer | None:
        """Joueur suivi sur ce serveur (Riot ID à la casse et aux espaces près, comme PlayerRef.same_name)."""
        row = self.conn.execute(
            f"SELECT {_PLAYER_COLUMNS} FROM tracked_players WHERE guild_id=? AND riot_key(riot_id, tag)=?",
            (guild_id, riot_key(riot_id, tag)),
        ).fetchone()
        return TrackedPlayer(**dict(row)) if row else None

    def player_by_puuid(self, puuid: str, guild_id: int) -> TrackedPlayer | None:
        """Joueur suivi sur ce serveur, quel que soit le nom sous lequel il a été ajouté."""
        row = self.conn.execute(
            f"SELECT {_PLAYER_COLUMNS} FROM tracked_players WHERE puuid=? AND guild_id=?", (puuid, guild_id)
        ).fetchone()
        return TrackedPlayer(**dict(row)) if row else None

    def players_linked_to(self, guild_id: int, discord_id: int) -> list[TrackedPlayer]:
        """Comptes suivis sur ce serveur et liés à ce membre Discord."""
        rows = self.conn.execute(
            f"SELECT {_PLAYER_COLUMNS} FROM tracked_players WHERE guild_id=? AND discord_id=? ORDER BY rowid",
            (guild_id, discord_id),
        ).fetchall()
        return [TrackedPlayer(**dict(r)) for r in rows]

    def link_discord(self, puuid: str, guild_id: int, discord_id: int | None) -> None:
        """Lie le compte à un membre Discord (None pour délier)."""
        with self.conn:
            self.conn.execute(
                "UPDATE tracked_players SET discord_id=? WHERE puuid=? AND guild_id=?",
                (discord_id, puuid, guild_id),
            )

    def rename_player(self, puuid: str, riot_id: str, tag: str) -> int:
        """Nouveau Riot ID d'un compte, sur tous les serveurs qui le suivent. Renvoie le nombre de lignes changées."""
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE tracked_players SET riot_id=?, tag=? WHERE puuid=? AND (riot_id<>? OR tag<>?)",
                (riot_id, tag, puuid, riot_id, tag),
            )
        return cursor.rowcount

    def get_all_players(self) -> list[TrackedPlayer]:
        rows = self.conn.execute(f"SELECT {_PLAYER_COLUMNS} FROM tracked_players ORDER BY rowid").fetchall()
        return [TrackedPlayer(**dict(r)) for r in rows]

    # ── Changement de clé Riot (voir key_change.py) ─────────
    def stale_puuids(self) -> dict[str, str | None]:
        """PUUID d'une ancienne clé, à remplacer → raison s'il n'a pas pu l'être (joueur introuvable)."""
        return {r["puuid"]: r["reason"] for r in self.conn.execute("SELECT puuid, reason FROM stale_puuids")}

    def mark_all_stale(self) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO stale_puuids (puuid, reason) SELECT DISTINCT puuid, NULL FROM tracked_players"
            )

    def set_stale_reason(self, puuid: str, reason: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE stale_puuids SET reason=? WHERE puuid=?", (reason, puuid))

    def replace_puuid(self, old: str, new: str) -> None:
        """Remplace un PUUID partout, en une transaction : tout ou rien, même si le bot s'arrête au milieu."""
        with self.conn:
            self.conn.execute("DELETE FROM stale_puuids WHERE puuid=?", (old,))
            if old == new:
                return
            self._merge_duplicates(old, new)
            for table in PUUID_TABLES:
                # OR IGNORE : une partie ou un point de LP déjà enregistré avec le nouveau PUUID est le même.
                self.conn.execute(f"UPDATE OR IGNORE {table} SET puuid=? WHERE puuid=?", (new, old))
                self.conn.execute(f"DELETE FROM {table} WHERE puuid=?", (old,))
            self.conn.execute("UPDATE puuid_aliases SET current_puuid=? WHERE current_puuid=?", (new, old))
            self.conn.execute("INSERT OR REPLACE INTO puuid_aliases VALUES (?, ?)", (old, new))
            self.conn.execute("DELETE FROM puuid_aliases WHERE old_puuid = current_puuid")

    def _merge_duplicates(self, old: str, new: str) -> None:
        """Joueur ajouté une deuxième fois sur un serveur avant la mise à jour de son PUUID : on garde la
        première ligne (série, rang), avec le lien Discord de l'autre s'il lui manque, et le dernier objectif."""
        pair = (old, new)
        self.conn.execute(
            "UPDATE tracked_players AS p SET discord_id = (SELECT q.discord_id FROM tracked_players q"
            "  WHERE q.guild_id = p.guild_id AND q.puuid IN (?, ?) AND q.discord_id IS NOT NULL)"
            " WHERE p.puuid IN (?, ?) AND p.discord_id IS NULL",
            pair * 2,
        )
        for table, newer in (
            ("tracked_players", "q.rowid < t.rowid"),
            ("goals", "(q.created_at, q.rowid) > (t.created_at, t.rowid)"),
        ):
            self.conn.execute(
                f"DELETE FROM {table} AS t WHERE t.puuid IN (?, ?) AND EXISTS (SELECT 1 FROM {table} q"
                f" WHERE q.guild_id = t.guild_id AND q.puuid IN (?, ?) AND q.puuid <> t.puuid AND {newer})",
                pair * 2,
            )

    def current_puuid(self, puuid: str) -> str:
        """PUUID actuel d'un compte : les boutons des anciens messages portent celui de l'ancienne clé."""
        row = self.conn.execute(
            "SELECT current_puuid FROM puuid_aliases WHERE old_puuid=?", (puuid,)
        ).fetchone()
        return row[0] if row else puuid

    def update_last_match_id(self, puuid: str, guild_id: int, match_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE tracked_players SET last_match_id=? WHERE puuid=? AND guild_id=?",
                (match_id, puuid, guild_id),
            )

    def update_live_game(self, puuid: str, guild_id: int, game_id: int) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE tracked_players SET live_game_id=? WHERE puuid=? AND guild_id=?",
                (game_id, puuid, guild_id),
            )

    def save_live_alert(self, guild_id: int, game_id: int, channel_id: int, message_id: int) -> None:
        """Retient l'alerte de début d'une partie, et oublie celles des parties finies depuis longtemps."""
        now = int(time.time())
        with self.conn:
            self.conn.execute("DELETE FROM live_alerts WHERE sent_at < ?", (now - LIVE_ALERT_KEPT_S,))
            self.conn.execute(
                "INSERT INTO live_alerts (guild_id, game_id, channel_id, message_id, sent_at)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT(guild_id, game_id) DO UPDATE SET"
                " channel_id=excluded.channel_id, message_id=excluded.message_id, sent_at=excluded.sent_at",
                (guild_id, game_id, channel_id, message_id, now),
            )

    def live_alert(self, guild_id: int, game_id: int, channel_id: int) -> int | None:
        """Message de l'alerte de début de cette partie, s'il est dans ce salon."""
        row = self.conn.execute(
            "SELECT message_id FROM live_alerts WHERE guild_id=? AND game_id=? AND channel_id=?",
            (guild_id, game_id, channel_id),
        ).fetchone()
        return row["message_id"] if row else None

    # ── Pronos ──────────────────────────────────────────────
    def predictions_open(self, guild_id: int, game_id: int) -> bool:
        """La partie a été annoncée sur ce serveur et le bot n'en a pas encore vu la fin."""
        row = self.conn.execute(
            "SELECT ended FROM live_alerts WHERE guild_id=? AND game_id=?", (guild_id, game_id)
        ).fetchone()
        return row is not None and not row["ended"]

    def add_prediction(self, guild_id: int, game_id: int, user_id: int, team_id: int) -> bool:
        """Enregistre un vote. False si ce membre a déjà voté."""
        with self.conn:
            cursor = self.conn.execute(
                "INSERT OR IGNORE INTO predictions (guild_id, game_id, user_id, team_id, voted_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (guild_id, game_id, user_id, team_id, int(time.time())),
            )
        return cursor.rowcount > 0

    def prediction_counts(self, guild_id: int, game_id: int) -> dict[int, int]:
        """Nombre de votes par équipe."""
        rows = self.conn.execute(
            "SELECT team_id, COUNT(*) AS votes FROM predictions WHERE guild_id=? AND game_id=? GROUP BY team_id",
            (guild_id, game_id),
        )
        return {row["team_id"]: row["votes"] for row in rows}

    def settle_predictions(
        self, guild_id: int, game_id: int, winner: int | None, ended_at: int | None
    ) -> list[SettledVote]:
        """Fin de partie : ferme les votes et attribue les points. Sans vainqueur (remake), rien ne compte.

        Les votes faits après la fin (le bot la voit avec quelques minutes de retard) sont effacés.
        """
        game = (guild_id, game_id)
        with self.conn:
            self.conn.execute("UPDATE live_alerts SET ended=1 WHERE guild_id=? AND game_id=?", game)
            if winner is None or ended_at is not None:
                self.conn.execute(
                    "DELETE FROM predictions WHERE guild_id=? AND game_id=? AND is_right IS NULL AND voted_at>=?",
                    (*game, 0 if winner is None else ended_at),
                )
            rows = self.conn.execute(
                "SELECT user_id, team_id FROM predictions WHERE guild_id=? AND game_id=? AND is_right IS NULL"
                " ORDER BY voted_at, user_id",
                game,
            ).fetchall()
            if winner is None or not rows:
                return []
            votes = settle({row["user_id"]: row["team_id"] for row in rows}, winner)
            self.conn.executemany(
                "UPDATE predictions SET is_right=?, points=? WHERE guild_id=? AND game_id=? AND user_id=?",
                [(vote.right, vote.points, *game, vote.user_id) for vote in votes],
            )
        return votes

    def settled_predictions(self, guild_id: int) -> list[SettledVote]:
        """Pronos terminés du serveur, du plus ancien au plus récent."""
        rows = self.conn.execute(
            "SELECT user_id, is_right, points FROM predictions WHERE guild_id=? AND is_right IS NOT NULL"
            " ORDER BY voted_at, game_id",
            (guild_id,),
        )
        return [SettledVote(row["user_id"], bool(row["is_right"]), row["points"]) for row in rows]

    def update_streak(self, puuid: str, guild_id: int, streak: int) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE tracked_players SET streak=? WHERE puuid=? AND guild_id=?",
                (streak, puuid, guild_id),
            )

    def update_rank(
        self, puuid: str, guild_id: int, tier: str | None, rank: str | None, lp: int | None = None
    ) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE tracked_players SET solo_tier=?, solo_rank=?, solo_lp=? WHERE puuid=? AND guild_id=?",
                (tier, rank, lp, puuid, guild_id),
            )

    def update_flex_rank(
        self, puuid: str, guild_id: int, tier: str, rank: str, lp: int | None = None
    ) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE tracked_players SET flex_tier=?, flex_rank=?, flex_lp=? WHERE puuid=? AND guild_id=?",
                (tier, rank, lp, puuid, guild_id),
            )

    # ── Historique des LP ───────────────────────────────────
    def record_lp(
        self, puuid: str, queue_id: int, total_lp: int, at: int, season_start: bool = False
    ) -> None:
        """Ajoute un point à la courbe, sauf si les LP n'ont pas bougé (compte suivi sur deux serveurs).

        `season_start` : premier point d'une nouvelle saison."""
        last = self.conn.execute(
            "SELECT total_lp FROM lp_history WHERE puuid=? AND queue_id=? ORDER BY recorded_at DESC LIMIT 1",
            (puuid, queue_id),
        ).fetchone()
        if last is not None and last[0] == total_lp:
            return
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO lp_history (puuid, queue_id, recorded_at, total_lp, season_start)"
                " VALUES (?, ?, ?, ?, ?)",
                (puuid, queue_id, at, total_lp, int(season_start)),
            )

    def lp_history(self, puuid: str, queue_id: int) -> list[LpPoint]:
        """Points de la saison en cours."""
        rows = self.conn.execute(
            "SELECT recorded_at, total_lp, season_start FROM lp_history WHERE puuid=? AND queue_id=?"
            " ORDER BY recorded_at",
            (puuid, queue_id),
        ).fetchall()
        start = max((i for i, r in enumerate(rows) if r["season_start"]), default=0)
        return [LpPoint(r["recorded_at"], r["total_lp"]) for r in rows[start:]]

    # ── Rang de fin de saison (voir seasons.py) ─────────────
    def season_rank(self, season: str, puuid: str, queue_id: int) -> Rank | None:
        row = self.conn.execute(
            "SELECT tier, division, lp, games FROM season_ranks WHERE season=? AND puuid=? AND queue_id=?",
            (season, puuid, queue_id),
        ).fetchone()
        return Rank(*row) if row else None

    def save_season_rank(self, season: str, puuid: str, queue_id: int, rank: Rank) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO season_ranks (season, puuid, queue_id, tier, division, lp, games, saved_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    season,
                    puuid,
                    queue_id,
                    rank.tier,
                    rank.division,
                    rank.lp,
                    rank.season_games,
                    int(time.time()),
                ),
            )

    # ── Résultats (classement) ──────────────────────────────
    def record_match_result(
        self,
        puuid: str,
        guild_id: int,
        match_id: str,
        win: bool,
        ended_at: int,
        stats: GameStats | None = None,
        lp_delta: int | None = None,
        duration: int | None = None,
        queue_id: int | None = None,
    ) -> None:
        """Enregistre le résultat d'une partie (ignoré s'il est déjà connu)."""
        s = stats
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO match_results"
                " (puuid, guild_id, match_id, win, ended_at,"
                "  kills, deaths, assists, vision, champion, team_id, lp_delta, duration, queue_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    puuid, guild_id, match_id, int(win), ended_at,
                    s and s.kills, s and s.deaths, s and s.assists, s and s.vision,
                    s and s.champion, s and s.team_id, lp_delta, duration, queue_id,
                ),
            )  # fmt: skip

    def results_between(self, guild_id: int, start: int, end: int) -> list[PlayerResults]:
        """Parties et victoires des joueurs suivis, terminées dans [start, end[ (secondes Unix)."""
        rows = self.conn.execute(
            """
            SELECT p.riot_id, p.tag, p.puuid, COUNT(*) AS games, SUM(r.win) AS wins
            FROM match_results r
            JOIN tracked_players p ON p.puuid = r.puuid AND p.guild_id = r.guild_id
            WHERE r.guild_id = ? AND r.ended_at >= ? AND r.ended_at < ?
            GROUP BY p.puuid
            """,
            (guild_id, start, end),
        ).fetchall()
        return [PlayerResults(**dict(r)) for r in rows]

    def games_between(self, guild_id: int, start: int, end: int) -> list[PlayedGame]:
        """Parties des joueurs suivis terminées dans [start, end[, avec leurs stats."""
        rows = self.conn.execute(
            """
            SELECT p.riot_id, p.tag, p.puuid, r.match_id, r.win, r.kills, r.deaths, r.assists,
                   r.vision, r.champion, r.team_id, r.lp_delta, r.queue_id
            FROM match_results r
            JOIN tracked_players p ON p.puuid = r.puuid AND p.guild_id = r.guild_id
            WHERE r.guild_id = ? AND r.ended_at >= ? AND r.ended_at < ?
            ORDER BY r.ended_at
            """,
            (guild_id, start, end),
        ).fetchall()
        return [PlayedGame(**{**dict(r), "win": bool(r["win"])}) for r in rows]

    # ── Historique de l'année (voir year_history.py) ────────
    def year_unlisted(self, year: int) -> list[str]:
        """Comptes dont la liste des parties reste à demander."""
        rows = self.conn.execute(
            "SELECT puuid FROM tracked_players WHERE puuid NOT IN (SELECT puuid FROM stale_puuids)"
            " AND puuid NOT IN (SELECT puuid FROM year_listed WHERE year=?) GROUP BY puuid ORDER BY MIN(rowid)",
            (year,),
        )
        return [r[0] for r in rows]

    def year_listed(self, year: int, puuid: str, match_ids: list[str]) -> None:
        """Note les parties à récupérer. Le compte a pu être retiré pendant la demande."""
        with self.conn:
            if not self.conn.execute("SELECT 1 FROM tracked_players WHERE puuid=?", (puuid,)).fetchone():
                return
            self.conn.executemany(
                "INSERT OR IGNORE INTO year_pending (puuid, match_id) SELECT ?1, ?2"
                " WHERE NOT EXISTS (SELECT 1 FROM year_games WHERE puuid=?1 AND match_id=?2)",
                [(puuid, match_id) for match_id in match_ids],
            )
            self.conn.execute("INSERT OR IGNORE INTO year_listed (puuid, year) VALUES (?, ?)", (puuid, year))

    def year_next_match(self) -> str | None:
        """Les parties en échec passent après les autres."""
        row = self.conn.execute(
            "SELECT match_id FROM year_pending ORDER BY attempts, rowid LIMIT 1"
        ).fetchone()
        return row[0] if row else None

    def year_pending_count(self) -> int:
        return self.conn.execute("SELECT COUNT(DISTINCT match_id) FROM year_pending").fetchone()[0]

    def year_failed(self, match_id: str) -> int:
        """Compte un échec ; renvoie leur nombre."""
        with self.conn:
            self.conn.execute("UPDATE year_pending SET attempts = attempts + 1 WHERE match_id=?", (match_id,))
        row = self.conn.execute(
            "SELECT MAX(attempts) FROM year_pending WHERE match_id=?", (match_id,)
        ).fetchone()
        return row[0] or 0

    def year_drop(self, match_id: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM year_pending WHERE match_id=?", (match_id,))

    def year_save(self, match: Match) -> None:
        """Enregistre la partie pour chaque joueur suivi (sauf remake) : elle n'est plus à récupérer."""
        tracked = {r[0] for r in self.conn.execute("SELECT puuid FROM tracked_players")}
        rows = [
            (p.puuid, match.match_id, int(p.win), p.deaths, p.pentas, p.champion, p.team_id, match.duration,
             match.ended_at or 0)
            for p in match.participants
            if p.puuid in tracked and not match.is_remake(p)
        ]  # fmt: skip
        with self.conn:
            self.conn.executemany("INSERT OR IGNORE INTO year_games VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
            self.conn.execute("DELETE FROM year_pending WHERE match_id=?", (match.match_id,))

    def year_games(self, guild_id: int, start: int, end: int) -> list[YearGame]:
        rows = self.conn.execute(
            "SELECT y.* FROM year_games y JOIN tracked_players p ON p.puuid = y.puuid"
            " WHERE p.guild_id=? AND y.ended_at >= ? AND y.ended_at < ?",
            (guild_id, start, end),
        )
        return [YearGame(**{**dict(r), "win": bool(r["win"])}) for r in rows]

    def year_progress(self, guild_id: int, year: int) -> dict[str, tuple[int, int] | None]:
        """PUUID des joueurs du serveur → (parties récupérées, restantes), None si la liste n'est pas connue.

        Une partie en échec n'est plus attendue : son nouvel essai passe après celles de tous les serveurs.
        """
        rows = self.conn.execute(
            "SELECT p.puuid, l.puuid IS NOT NULL AS listed,"
            " (SELECT COUNT(*) FROM year_games g WHERE g.puuid = p.puuid) AS done,"
            " (SELECT COUNT(*) FROM year_pending w WHERE w.puuid = p.puuid AND w.attempts = 0) AS pending"
            " FROM tracked_players p LEFT JOIN year_listed l ON l.puuid = p.puuid AND l.year = ?"
            " WHERE p.guild_id=? ORDER BY p.rowid",
            (year, guild_id),
        )
        return {r["puuid"]: (r["done"], r["pending"]) if r["listed"] else None for r in rows}

    # ── Sessions de jeu ─────────────────────────────────────
    def games_after(self, puuid: str, guild_id: int, after: int) -> list[SessionGame]:
        """Parties d'un joueur terminées strictement après `after`, dans l'ordre."""
        rows = self.conn.execute(
            """
            SELECT match_id, win, ended_at, duration, champion, kills, deaths, assists, lp_delta, queue_id
            FROM match_results
            WHERE puuid = ? AND guild_id = ? AND ended_at > ?
            ORDER BY ended_at
            """,
            (puuid, guild_id, after),
        ).fetchall()
        return [SessionGame(**{**dict(r), "win": bool(r["win"])}) for r in rows]

    def last_game_end(self, puuid: str, guild_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT MAX(ended_at) FROM match_results WHERE puuid = ? AND guild_id = ?",
            (puuid, guild_id),
        ).fetchone()
        return row[0]

    def last_game(self, puuid: str, guild_id: int) -> tuple[str, int] | None:
        """(match, fin) de la dernière partie enregistrée : ni ARAM, ni Arène."""
        row = self.conn.execute(
            "SELECT match_id, ended_at FROM match_results WHERE puuid = ? AND guild_id = ?"
            " ORDER BY ended_at DESC LIMIT 1",
            (puuid, guild_id),
        ).fetchone()
        return (row["match_id"], row["ended_at"]) if row else None

    def session_recap_at(self, puuid: str, guild_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT session_recap_at FROM tracked_players WHERE puuid = ? AND guild_id = ?",
            (puuid, guild_id),
        ).fetchone()
        return row[0] if row else None

    def set_session_recap_at(self, puuid: str, guild_id: int, ended_at: int) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE tracked_players SET session_recap_at=? WHERE puuid=? AND guild_id=?",
                (ended_at, puuid, guild_id),
            )

    def guilds_with_channel(self) -> list[tuple[int, int]]:
        """(serveur, salon d'alerte) de chaque serveur configuré."""
        rows = self.conn.execute("SELECT guild_id, channel_id FROM config ORDER BY guild_id").fetchall()
        return [(r["guild_id"], r["channel_id"]) for r in rows]

    # ── Objectifs de rang ───────────────────────────────────
    def set_goal(
        self,
        puuid: str,
        guild_id: int,
        target_tier: str,
        target_division: str,
        start_lp: int | None,
        deadline: str | None,
        created_at: int,
    ) -> None:
        """Fixe (ou remplace) l'objectif d'un compte : la progression repart de zéro."""
        with self.conn:
            self.conn.execute(
                f"INSERT OR REPLACE INTO goals ({_GOAL_COLUMNS})"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', NULL, 0)",
                (
                    puuid,
                    guild_id,
                    target_tier,
                    target_division,
                    start_lp,
                    start_lp,
                    deadline,
                    created_at,
                    created_at,
                ),
            )

    def get_goal(self, puuid: str, guild_id: int) -> dict | None:
        row = self.conn.execute(
            f"SELECT {_GOAL_COLUMNS} FROM goals WHERE puuid=? AND guild_id=?", (puuid, guild_id)
        ).fetchone()
        return dict(row) if row else None

    def list_goals(self, guild_id: int) -> list[dict]:
        """Objectifs des joueurs suivis sur ce serveur, dans l'ordre d'ajout des joueurs."""
        columns = ", ".join(f"g.{c.strip()}" for c in _GOAL_COLUMNS.split(","))
        rows = self.conn.execute(
            f"SELECT {columns} FROM goals g"
            " JOIN tracked_players p ON p.puuid = g.puuid AND p.guild_id = g.guild_id"
            " WHERE g.guild_id=? ORDER BY p.rowid",
            (guild_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_goal(self, puuid: str, guild_id: int, **fields: object) -> None:
        unknown = set(fields) - _GOAL_UPDATABLE
        if unknown:
            raise ValueError(f"Colonnes non modifiables : {unknown}")
        if not fields:
            return
        assignments = ", ".join(f"{name}=?" for name in fields)
        with self.conn:
            self.conn.execute(
                f"UPDATE goals SET {assignments} WHERE puuid=? AND guild_id=?",
                (*fields.values(), puuid, guild_id),
            )

    def delete_goal(self, puuid: str, guild_id: int) -> bool:
        with self.conn:
            cursor = self.conn.execute("DELETE FROM goals WHERE puuid=? AND guild_id=?", (puuid, guild_id))
        return cursor.rowcount > 0

    # ── Salon d'alerte ──────────────────────────────────────
    def set_channel(self, guild_id: int, channel_id: int) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO config (guild_id, channel_id) VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id=excluded.channel_id
                """,
                (guild_id, channel_id),
            )

    def get_channel(self, guild_id: int) -> int | None:
        row = self.conn.execute("SELECT channel_id FROM config WHERE guild_id=?", (guild_id,)).fetchone()
        return row["channel_id"] if row else None

    # ── Panneau (/setup_panel) ──────────────────────────────
    def save_panel(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO panels (guild_id, channel_id, message_id) VALUES (?, ?, ?)",
                (guild_id, channel_id, message_id),
            )

    def get_panel(self, guild_id: int) -> tuple[int, int] | None:
        """(salon, message) du panneau de ce serveur."""
        row = self.conn.execute(
            "SELECT channel_id, message_id FROM panels WHERE guild_id=?", (guild_id,)
        ).fetchone()
        return (row["channel_id"], row["message_id"]) if row else None

    def delete_panel(self, guild_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM panels WHERE guild_id=?", (guild_id,))

    def guilds_with_panel(self) -> list[int]:
        return [r[0] for r in self.conn.execute("SELECT guild_id FROM panels ORDER BY guild_id")]

    # ── Langue ──────────────────────────────────────────────
    def set_language(self, guild_id: int, language: str) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO guild_settings (guild_id, language) VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET language=excluded.language
                """,
                (guild_id, language),
            )

    def saved_language(self, guild_id: int | None) -> str | None:
        """Langue enregistrée pour ce serveur (/language ou premier /setup_channel), None sinon."""
        if guild_id is None:
            return None
        row = self.conn.execute(
            "SELECT language FROM guild_settings WHERE guild_id=?", (guild_id,)
        ).fetchone()
        return row["language"] if row else None

    def get_language(self, guild_id: int | None) -> str:
        """Langue du serveur hors d'une interaction (alertes, mentions) : français si rien n'est enregistré."""
        return self.saved_language(guild_id) or DEFAULT_LANGUAGE

    # ── Réglages (/settings) ────────────────────────────────
    def get_option(self, guild_id: int, name: str) -> bool:
        row = self.conn.execute(
            "SELECT value FROM guild_options WHERE guild_id=? AND name=?", (guild_id, name)
        ).fetchone()
        return bool(row["value"]) if row else GUILD_OPTIONS[name]

    def set_option(self, guild_id: int, name: str, value: bool) -> None:
        if name not in GUILD_OPTIONS:
            raise ValueError(f"Réglage inconnu : {name}")
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO guild_options (guild_id, name, value) VALUES (?, ?, ?)
                ON CONFLICT(guild_id, name) DO UPDATE SET value=excluded.value
                """,
                (guild_id, name, int(value)),
            )

    def close(self) -> None:
        self.conn.close()
