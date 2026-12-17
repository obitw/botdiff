"""Changement de clé Riot : les PUUID enregistrés sont remplacés, sans rien perdre (voir key_change.py)."""

from __future__ import annotations

import gzip
import inspect
import sqlite3
from collections import Counter
from typing import Any
from urllib.parse import unquote

import pytest

import bot as bot_module
import key_change
from bot import BotDiff
from cogs.tracking import CycleCache, PlayerActivity, TrackingCog
from database import PUUID_TABLES, Database
from disk_cache import DiskCache
from embeds.views import ProfileButton
from key_change import NOT_FOUND, OTHER_ACCOUNT, update_puuids
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO
from riot_api import RiotAPI, RiotAPIError

from .conftest import (
    CHANNEL_ID,
    GUILD_2,
    GUILD_ID,
    USER_ID,
    FakeInteraction,
    embeds_of,
    invoke,
    make_match,
    make_participant,
)

OLD, NEW, THIRD = "cleA", "cleB", "cleC"
NAMES = {"alice": ("Alice", "EUW"), "bob": ("Bob", "EUW"), "chloe": ("Chloé", "EUW")}


class KeyedRiot(RiotAPI):
    """Riot simulé au niveau HTTP : un PUUID n'est lisible qu'avec la clé qui l'a donné, comme en vrai."""

    def __init__(self, key: str, disk: DiskCache | None = None) -> None:
        super().__init__(key, rate_limits=[], disk=disk)
        self.names = dict(NAMES)  # compte → Riot ID actuel
        self.players_of = {"EUW1_1": ["alice", "bob", "chloe"]}
        self.history = ["EUW1_1"]
        self.down: RiotAPIError | None = None
        self.down_after: int | None = None  # panne après ce nombre de recherches par Riot ID
        self.crash_after: int | None = None  # arrêt brutal du bot, pareil
        self.calls: Counter[str] = Counter()

    def puuid(self, account: str) -> str:
        return f"{self.api_key}-{account}"

    def _account(self, puuid: str) -> str:
        key, _, account = puuid.partition("-")
        if key != self.api_key:
            raise RiotAPIError(
                400, f'{{"status":{{"message":"Bad Request - Exception decrypting {puuid}"}}}}'
            )
        return account

    async def _request(self, url: str, params: dict[str, Any] | None = None) -> Any:
        parts = [unquote(p) for p in url.split("/")]
        kind = "riot_id" if "by-riot-id" in parts else "match" if "match" in parts else "puuid"
        self.calls[kind] += 1
        if kind == "riot_id" and self.crash_after is not None and self.calls[kind] > self.crash_after:
            raise KeyboardInterrupt
        if self.down or (
            kind == "riot_id" and self.down_after is not None and self.calls[kind] > self.down_after
        ):
            raise self.down or RiotAPIError(503, "Service unavailable")
        if kind == "riot_id":
            name, tag = parts[-2], parts[-1]
            for account, riot_id in self.names.items():
                if tuple(x.lower() for x in riot_id) == (name.lower(), tag.lower()):
                    return {"puuid": self.puuid(account), "gameName": riot_id[0], "tagLine": riot_id[1]}
            raise RiotAPIError(404, "Data not found")
        if parts[-1] == "ids":
            self._account(parts[-2])
            return self.history
        if "match" in parts:
            if parts[-1] not in self.players_of:
                raise RiotAPIError(404, "match not found")
            people = [make_participant(self.puuid(a), 100, True) for a in self.players_of[parts[-1]]]
            return make_match(parts[-1], people)
        if "active-games" in parts:
            self._account(parts[-1])
            raise RiotAPIError(404, "not in game")
        account = self._account(parts[-1])
        if "region" in parts:
            return {"region": "euw1"}
        if "league" in parts:
            return []
        if account not in self.names:
            raise RiotAPIError(404, "Data not found")
        name, tag = self.names[account]
        return {"puuid": parts[-1], "gameName": name, "tagLine": tag}


def fill(db: Database) -> None:
    """Trois joueurs, Alice sur deux serveurs, avec tout ce que le bot retient."""
    for guild_id, account in (
        (GUILD_ID, "alice"),
        (GUILD_ID, "bob"),
        (GUILD_ID, "chloe"),
        (GUILD_2, "alice"),
    ):
        puuid = f"{OLD}-{account}"
        db.add_player(*NAMES[account], puuid, guild_id)
        db.update_last_match_id(puuid, guild_id, "EUW1_1")
        db.update_streak(puuid, guild_id, -4)
        db.update_rank(puuid, guild_id, "GOLD", "II", 40)
        db.update_flex_rank(puuid, guild_id, "SILVER", "I", 10)
        db.record_match_result(puuid, guild_id, "EUW1_0", True, 1000, lp_delta=20)
        db.record_match_result(puuid, guild_id, "EUW1_1", False, 2000, lp_delta=-18)
        db.set_session_recap_at(puuid, guild_id, 1500)
        db.set_goal(puuid, guild_id, "PLATINUM", "IV", 1200, "2027-01-31", 900)
    for at, lp in ((1000, 1220), (2000, 1202)):
        db.record_lp(f"{OLD}-alice", QUEUE_RANKED_SOLO, lp, at)
        db.record_lp(f"{OLD}-alice", QUEUE_RANKED_FLEX, lp - 300, at)
    db.link_discord(f"{OLD}-alice", GUILD_ID, USER_ID)
    db.set_channel(GUILD_ID, CHANNEL_ID)


def dump(db: Database) -> dict[str, list[tuple]]:
    """Tout le contenu de la base, ligne par ligne."""
    tables = [r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return {t: sorted((tuple(r) for r in db.conn.execute(f"SELECT * FROM {t}")), key=repr) for t in tables}


def with_key(content: dict[str, list[tuple]], key: str, accounts: set[str]) -> dict[str, list[tuple]]:
    """Le même contenu, où seuls les PUUID de ces comptes ont changé de clé."""
    swap = {f"{OLD}-{a}": f"{key}-{a}" for a in accounts}
    return {
        table: sorted((tuple(swap.get(v, v) for v in row) for row in rows), key=repr)
        for table, rows in content.items()
        if table in PUUID_TABLES or table in ("config", "guild_settings", "guild_options")
    }


def data(db: Database) -> dict[str, list[tuple]]:
    return with_key(dump(db), NEW, set())


class Backups:
    def __init__(self, db: Database, fail: bool = False) -> None:
        self.db, self.fail = db, fail
        self.contents: list[dict[str, list[tuple]]] = []

    async def __call__(self) -> None:
        if self.fail:
            raise OSError("disque plein")
        self.contents.append(dump(self.db))


@pytest.fixture(autouse=True)
def no_wait(monkeypatch) -> None:
    monkeypatch.setattr(key_change, "PROBE_DELAYS_S", (0, 0))


@pytest.fixture
def filled(db) -> Database:
    fill(db)
    return db


@pytest.fixture
def disk(tmp_path) -> DiskCache:
    cache = DiskCache(tmp_path / "cache.db")
    yield cache
    cache.close()


# ── Même clé ────────────────────────────────────────────────
async def test_meme_cle_rien_ne_change(filled, disk) -> None:
    riot = KeyedRiot(OLD, disk)
    await riot.get_player("Alice", "EUW")
    await riot.get_match("EUW1_1")
    riot.calls.clear()
    before, backups = dump(filled), Backups(filled)

    report = await update_puuids(riot, filled, disk, backups)

    assert dump(filled) == before and backups.contents == []
    assert (report.started, report.updated, report.missing) == (False, [], [])
    assert riot.calls == {"puuid": 1}  # une seule requête par démarrage
    assert disk.match_count() == 1 and disk.any_puuid() == f"{OLD}-alice"


async def test_meme_cle_compte_supprime_chez_riot(filled) -> None:
    """404 : le PUUID est lisible, c'est le compte qui n'existe plus. Ce n'est pas un changement de clé."""
    riot = KeyedRiot(OLD)
    del riot.names["alice"]
    before = dump(filled)
    await update_puuids(riot, filled, None, Backups(filled))
    assert dump(filled) == before


async def test_base_vide(db) -> None:
    riot = KeyedRiot(NEW)
    report = await update_puuids(riot, db, None, Backups(db))
    assert not report.started and not riot.calls


# ── Nouvelle clé ────────────────────────────────────────────
async def test_nouvelle_cle_remplace_partout_sans_rien_perdre(filled) -> None:
    before = dump(filled)
    boards = [filled.results_between(g, 0, 5000) for g in (GUILD_ID, GUILD_2)]
    backups = Backups(filled)

    report = await update_puuids(KeyedRiot(NEW), filled, None, backups)

    assert data(filled) == with_key(before, NEW, {"alice", "bob", "chloe"})
    assert len(report.updated) == 3 and not report.missing and filled.stale_puuids() == {}
    assert backups.contents == [before]  # sauvegarde faite avant le moindre changement
    for guild_id, board in zip((GUILD_ID, GUILD_2), boards, strict=True):
        after = filled.results_between(guild_id, 0, 5000)
        assert sorted((r.riot_id, r.games, r.wins) for r in after) == sorted(
            (r.riot_id, r.games, r.wins) for r in board
        )
    # Au démarrage suivant, plus rien à faire.
    riot = KeyedRiot(NEW)
    await update_puuids(riot, filled, None, backups)
    assert riot.calls == {"puuid": 1} and len(backups.contents) == 1


def test_toutes_les_tables_avec_un_puuid_sont_prevues(db) -> None:
    tables = [r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    with_puuid = {t for t in tables if "puuid" in {c[1] for c in db.conn.execute(f"PRAGMA table_info({t})")}}
    assert with_puuid == {*PUUID_TABLES, "stale_puuids"}


async def test_caches_de_l_ancienne_cle_oublies(filled, disk) -> None:
    old = KeyedRiot(OLD, disk)
    await old.get_player("Alice", "EUW")
    await old.get_match("EUW1_1")
    await old.platform_of(f"{OLD}-alice")
    disk.put("lolalytics:ahri", {"kills": 7}, 3600)

    riot = KeyedRiot(NEW, disk)
    await update_puuids(riot, filled, disk, Backups(filled))

    assert (await riot.get_player("alice", "euw")).puuid == f"{NEW}-alice"
    assert (await riot.get_match("EUW1_1")).participant(f"{NEW}-alice") is not None
    assert disk.get(f"platform:{OLD}-alice") is None
    assert disk.get("lolalytics:ahri") == {"kills": 7}  # sans PUUID : gardé


async def test_sauvegarde_impossible_rien_n_est_touche(filled, disk) -> None:
    before = dump(filled)
    report = await update_puuids(KeyedRiot(NEW, disk), filled, disk, Backups(filled, fail=True))
    assert report.aborted and dump(filled) == before
    # Le démarrage suivant recommence normalement.
    await update_puuids(KeyedRiot(NEW, disk), filled, disk, Backups(filled))
    assert data(filled) == with_key(before, NEW, {"alice", "bob", "chloe"})


# ── Joueur introuvable ──────────────────────────────────────
async def test_joueur_introuvable_garde_et_signale(filled, caplog) -> None:
    before = dump(filled)
    riot = KeyedRiot(NEW)
    riot.names["bob"] = ("Bobby", "EUW")

    report = await update_puuids(riot, filled, None, Backups(filled))

    assert [p.display for p in report.missing] == ["Bob#EUW"] and "Bob#EUW" in report.summary()
    assert "Bob#EUW" in caplog.text
    assert data(filled) == with_key(before, NEW, {"alice", "chloe"})  # Bob intact, les autres à jour
    assert filled.stale_puuids() == {f"{OLD}-bob": NOT_FOUND}

    # Retenté à chaque démarrage, sans nouvelle sauvegarde : s'il réapparaît, il est mis à jour.
    backups = Backups(filled)
    await update_puuids(KeyedRiot(NEW), filled, None, backups)
    assert data(filled) == with_key(before, NEW, {"alice", "bob", "chloe"})
    assert backups.contents == [] and filled.stale_puuids() == {}


async def test_pseudo_repris_par_un_autre_compte(filled) -> None:
    """Bob a changé de pseudo et quelqu'un d'autre a pris « Bob#EUW » : il n'hérite pas de ses LP."""
    riot = KeyedRiot(NEW)
    riot.names["bob"] = ("Bobby", "EUW")
    riot.names["intrus"] = ("Bob", "EUW")
    await update_puuids(riot, filled, None, Backups(filled))
    assert filled.stale_puuids() == {f"{OLD}-bob": OTHER_ACCOUNT}
    assert filled.player_by_puuid(f"{NEW}-intrus", GUILD_ID) is None


async def test_derniere_partie_inconnue_de_riot(filled) -> None:
    """Partie trop ancienne : rien à comparer, on se fie au Riot ID."""
    riot = KeyedRiot(NEW)
    riot.players_of = {}
    assert len((await update_puuids(riot, filled, None, Backups(filled))).updated) == 3


async def test_introuvable_dans_list_et_saute_par_le_suivi(bot, cmds, filled, monkeypatch) -> None:
    riot = KeyedRiot(NEW)
    riot.names["bob"] = ("Bobby", "EUW")
    bot.riot = riot
    await update_puuids(riot, filled, None, Backups(filled))

    it = FakeInteraction(bot)
    await invoke(cmds, cmds.list_players, it)
    lines = embeds_of(it.sent[0])[0].description.split("\n")
    assert [("introuvable" in line) for line in lines] == [False, True, False]

    asked: list[str] = []

    async def recent(puuid: str, *_: Any) -> list[str]:
        asked.append(puuid)
        return ["EUW1_1"]

    monkeypatch.setattr(riot, "recent_match_ids", recent)
    await TrackingCog(bot).run_cycle()
    assert set(asked) == {f"{NEW}-alice", f"{NEW}-chloe"}


# ── Interruptions ───────────────────────────────────────────
async def test_arret_au_milieu_puis_reprise(tmp_path) -> None:
    db = Database(tmp_path / "x.db")
    fill(db)
    before = dump(db)
    riot = KeyedRiot(NEW)
    riot.crash_after = 1
    with pytest.raises(KeyboardInterrupt):
        await update_puuids(riot, db, None, Backups(db))
    db.close()

    db = Database(tmp_path / "x.db")  # redémarrage
    assert data(db) == with_key(before, NEW, {"alice"})
    assert set(db.stale_puuids()) == {f"{OLD}-bob", f"{OLD}-chloe"}
    riot, backups = KeyedRiot(NEW), Backups(db)
    report = await update_puuids(riot, db, None, backups)
    assert data(db) == with_key(before, NEW, {"alice", "bob", "chloe"})
    assert len(report.updated) == 2 and riot.calls["riot_id"] == 2  # Alice n'est pas refaite
    assert backups.contents == []  # la première sauvegarde, complète, suffit
    db.close()


def test_remplacement_tout_ou_rien(filled) -> None:
    """Erreur au milieu d'un joueur : aucune table n'est à moitié modifiée."""
    filled.mark_all_stale()
    before = dump(filled)
    filled.conn.execute("CREATE TRIGGER boum BEFORE UPDATE ON goals BEGIN SELECT RAISE(ABORT, 'boum'); END")
    with pytest.raises(sqlite3.IntegrityError):
        filled.replace_puuid(f"{OLD}-alice", f"{NEW}-alice")
    assert dump(filled) == before


@pytest.mark.parametrize("status", [0, 401, 403, 429, 500, 503])
async def test_riot_en_panne_ou_cle_refusee(filled, status) -> None:
    riot, before, backups = KeyedRiot(NEW), dump(filled), Backups(filled)
    riot.down = RiotAPIError(status, "erreur")
    report = await update_puuids(riot, filled, None, backups)
    assert report.unsure and dump(filled) == before and backups.contents == []


async def test_panne_au_milieu(filled) -> None:
    before = dump(filled)
    riot = KeyedRiot(NEW)
    riot.down_after = 1
    report = await update_puuids(riot, filled, None, Backups(filled))
    assert (len(report.updated), report.postponed, report.missing) == (1, 2, [])
    assert set(filled.stale_puuids().values()) == {None}  # pas « introuvables » : à reprendre
    await update_puuids(KeyedRiot(NEW), filled, None, Backups(filled))
    assert data(filled) == with_key(before, NEW, {"alice", "bob", "chloe"})


async def test_panne_generale_on_n_insiste_pas(filled, monkeypatch) -> None:
    monkeypatch.setattr(key_change, "MAX_FAILURES_IN_A_ROW", 2)
    riot = KeyedRiot(NEW)
    riot.down_after = 0
    report = await update_puuids(riot, filled, None, Backups(filled))
    assert riot.calls["riot_id"] == 2 and report.postponed == 3


@pytest.mark.parametrize("key", [THIRD, OLD], ids=["troisieme_cle", "retour_a_l_ancienne"])
async def test_cle_changee_encore_avant_la_fin(filled, disk, key) -> None:
    before = dump(filled)
    riot = KeyedRiot(NEW, disk)
    riot.down_after = 1
    await update_puuids(riot, filled, disk, Backups(filled))
    await update_puuids(KeyedRiot(key, disk), filled, disk, Backups(filled))
    assert data(filled) == with_key(before, key, {"alice", "bob", "chloe"})
    assert filled.stale_puuids() == {}


# ── Joueur ajouté deux fois ─────────────────────────────────
async def test_joueur_rajoute_avant_la_mise_a_jour(filled) -> None:
    """Riot en panne au démarrage, puis /add d'un joueur déjà suivi : une seule ligne à la fin, l'ancienne."""
    new = f"{NEW}-bob"
    filled.add_player("Bob", "EUW", new, GUILD_ID)
    filled.link_discord(new, GUILD_ID, USER_ID)
    filled.record_match_result(new, GUILD_ID, "EUW1_1", False, 2000)
    filled.record_match_result(new, GUILD_ID, "EUW1_2", True, 3000)
    filled.set_goal(new, GUILD_ID, "DIAMOND", "IV", 1300, None, 2500)

    await update_puuids(KeyedRiot(NEW), filled, None, Backups(filled))

    (bob,) = [p for p in filled.list_players(GUILD_ID) if p.riot_id == "Bob"]
    assert (bob.puuid, bob.streak, bob.solo_lp, bob.discord_id) == (new, -4, 40, USER_ID)
    assert [g.match_id for g in filled.games_after(new, GUILD_ID, 0)] == ["EUW1_0", "EUW1_1", "EUW1_2"]
    assert filled.get_goal(new, GUILD_ID)["target_tier"] == "DIAMOND"  # le dernier fixé
    assert f"{OLD}-bob" not in repr(data(filled))


def test_remove_efface_aussi_le_suivi_du_changement(filled) -> None:
    filled.mark_all_stale()
    filled.replace_puuid(f"{OLD}-bob", f"{NEW}-bob")
    filled.remove_player("Bob", "EUW", GUILD_ID)
    filled.remove_player("Chloé", "EUW", GUILD_ID)
    assert "bob" not in repr(dump(filled)) and "chloe" not in repr(dump(filled))


# ── Dans le bot ─────────────────────────────────────────────
async def test_bouton_profil_d_un_ancien_message(bot, filled, monkeypatch) -> None:
    for key in (NEW, THIRD):  # deux changements de suite
        bot.riot = KeyedRiot(key)
        await update_puuids(bot.riot, filled, None, Backups(filled))
    seen = []

    async def load_profile(riot, db, player, *_):
        seen.append(player.puuid)
        return [], [], None

    monkeypatch.setattr("services.load_profile", load_profile)
    for key in (OLD, NEW, THIRD):
        await ProfileButton(f"{key}-alice").callback(FakeInteraction(bot))
    assert seen == [f"{THIRD}-alice"] * 3


async def test_au_demarrage_du_bot(filled, disk, tmp_path, monkeypatch) -> None:
    """Sauvegarde restaurable sur le disque, puis une partie jouée pendant l'arrêt est bien annoncée."""
    monkeypatch.setattr("cogs.backup.BACKUP_DIR", tmp_path / "backups")
    monkeypatch.delenv("BACKUP_WEBHOOK", raising=False)
    bot = BotDiff(riot_api=KeyedRiot(NEW, disk), db=filled, disk=disk)
    before = dump(filled)
    await bot._update_puuids()

    (path,) = (tmp_path / "backups").iterdir()
    restored = sqlite3.connect(":memory:")
    restored.deserialize(gzip.decompress(path.read_bytes()))
    assert {r[0] for r in restored.execute("SELECT puuid FROM tracked_players")} == {
        f"{OLD}-{a}" for a in NAMES
    }
    assert data(filled) == with_key(before, NEW, set(NAMES))
    assert not hasattr(bot, "_key_change_task")

    bot.riot.players_of["EUW1_2"] = ["alice"]
    bot.riot.history = ["EUW1_2", "EUW1_1"]
    player = filled.player_by_puuid(f"{NEW}-alice", GUILD_ID)
    cache = CycleCache(bot, None, PlayerActivity())
    assert await TrackingCog(bot)._new_match_ids(player, cache) == ["EUW1_2"]


async def test_verification_refaite_si_riot_etait_en_panne(filled, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("cogs.backup.BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(bot_module, "KEY_CHANGE_RETRY_S", 0)
    monkeypatch.delenv("BACKUP_WEBHOOK", raising=False)
    bot = BotDiff(riot_api=KeyedRiot(NEW), db=filled)
    before = dump(filled)
    bot.riot.down = RiotAPIError(503, "panne")
    await bot._update_puuids()
    assert dump(filled) == before
    bot.riot.down = None
    await bot._key_change_task
    assert data(filled) == with_key(before, NEW, set(NAMES))


def test_avant_les_commandes_et_les_boucles() -> None:
    source = inspect.getsource(BotDiff.setup_hook)
    assert source.index("_update_puuids") < source.index("load_extension")
