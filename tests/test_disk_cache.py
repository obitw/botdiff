"""Cache disque : parties, comptes, moyennes lolalytics et icônes gardés après un redémarrage."""

from __future__ import annotations

import os
import time

import pytest

import lolalytics
from disk_cache import DiskCache
from embeds import images
from lolalytics import ChampionAverages, Lolalytics
from models import PlayerRef
from riot_api import RiotAPI, RiotAPIError

from .conftest import FakeRiot
from .test_models_ranks_images import _ORIGINAL_DOWNLOAD, _FakeSession


@pytest.fixture
def disk(tmp_path) -> DiskCache:
    cache = DiskCache(tmp_path / "cache.db")
    yield cache
    cache.close()


def restarted(disk: DiskCache) -> FakeRiot:
    """Nouveau client (mémoire vide), même fichier de cache : comme après un redémarrage du bot."""
    riot = FakeRiot()
    riot.disk = disk
    return riot


# ── Parties ─────────────────────────────────────────────────
async def test_partie_relue_sur_disque_apres_redemarrage(disk) -> None:
    first = restarted(disk)
    match = await first.get_match("EUW1_200")
    assert first.calls["match_detail"] == 1

    second = restarted(disk)
    again = await second.get_match("EUW1_200")
    assert second.calls["match_detail"] == 0
    assert again == match
    assert second.stats.cache_saved == 1
    assert disk.match_count() == 1


async def test_entree_illisible_redemandee_a_riot(disk) -> None:
    disk.put_match("EUW1_200", {"pas": "une partie"})
    riot = restarted(disk)
    await riot.get_match("EUW1_200")
    assert riot.calls["match_detail"] == 1
    assert "info" in disk.get_match("EUW1_200")  # remplacée par la bonne version


async def test_erreur_riot_pas_gardee_sur_disque(disk) -> None:
    riot = restarted(disk)
    with pytest.raises(RiotAPIError):
        await riot.get_match("EUW1_999")
    assert disk.get_match("EUW1_999") is None


def test_fichier_abime_recree_vide(tmp_path) -> None:
    path = tmp_path / "cache.db"
    path.write_bytes(b"ceci n'est pas une base SQLite" * 100)
    cache = DiskCache(path)
    cache.put_match("M1", {"info": {}})
    assert cache.get_match("M1") == {"info": {}}
    cache.close()


# ── Comptes ─────────────────────────────────────────────────
async def test_compte_garde_un_jour(disk, monkeypatch) -> None:
    calls = []

    async def request(url, params=None):
        calls.append(url)
        return {"puuid": "P-1", "gameName": "Faker", "tagLine": "KR1"}

    exact = PlayerRef("Faker", "KR1", "P-1")
    riot = RiotAPI("K", disk=disk)
    monkeypatch.setattr(riot, "_request", request)
    assert await riot.get_player("FAKER", "kr1") == exact
    # Depuis le cache aussi : le nom exact, pas celui tapé (casse et espaces autour ignorés).
    assert await RiotAPI("K", disk=disk).get_player("faker ", "kr1") == exact
    assert len(calls) == 1

    monkeypatch.setattr(RiotAPI, "ACCOUNT_CACHE_S", 0)
    await riot.get_player("Faker", "KR1")
    assert len(calls) == 2  # trop ancien : redemandé


def test_ancien_cache_des_comptes_remplace(tmp_path) -> None:
    import sqlite3

    path = tmp_path / "cache.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE accounts (riot_key TEXT PRIMARY KEY, puuid TEXT, saved_at REAL)")
    conn.execute("INSERT INTO accounts VALUES ('faker#kr1', 'P-1', 9999999999)")
    conn.commit()
    conn.close()

    cache = DiskCache(path)
    assert cache.get_player("Faker", "KR1", 3600) is None  # nom exact inconnu : redemandé à Riot
    cache.put_player("faker", "kr1", PlayerRef("Faker", "KR1", "P-1"))
    assert cache.get_player("FAKER", "KR1", 3600) == PlayerRef("Faker", "KR1", "P-1")
    cache.close()


# ── Valeurs avec expiration ─────────────────────────────────
def test_valeur_expiree(disk) -> None:
    disk.put("a", {"x": 1}, ttl=60)
    disk.put("b", {"x": 2}, ttl=-1)
    assert disk.get("a") == {"x": 1}
    assert disk.get("b") is None
    disk.prune_expired()
    assert disk.conn.execute("SELECT COUNT(*) FROM kv").fetchone()[0] == 1


async def test_moyennes_lolalytics_relues_sur_disque(disk, monkeypatch) -> None:
    fetched = []
    expected = ChampionAverages(kills=5, deaths=4, assists=7, cs=160, damage=20000, gold=11000, games=10)

    async def fetch(self, url, params):
        fetched.append(url)
        return "html"

    monkeypatch.setattr(Lolalytics, "_fetch", fetch)
    monkeypatch.setattr(lolalytics, "parse_averages", lambda html: expected)
    assert await Lolalytics(disk).averages("Ahri", "gold", "MIDDLE") == expected
    assert await Lolalytics(disk).averages("Ahri", "gold", "MIDDLE") == expected  # nouveau processus
    assert len(fetched) == 1


# ── Icônes ──────────────────────────────────────────────────
@pytest.fixture
def image_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(images, "download_image", _ORIGINAL_DOWNLOAD)
    monkeypatch.setattr(images, "_image_cache", type(images._image_cache)())
    session = _FakeSession()
    monkeypatch.setattr(images.utils, "get_session", lambda: session)
    images.configure_disk_cache(tmp_path / "images")
    return session


async def test_icone_relue_sur_disque_apres_redemarrage(image_disk, monkeypatch) -> None:
    url = "https://ddragon.leagueoflegends.com/cdn/14.6.1/img/champion/Ahri.png"
    assert await images.download_image(url) is not None
    monkeypatch.setattr(images, "_image_cache", type(images._image_cache)())  # mémoire vidée
    assert await images.download_image(url) is not None
    assert image_disk.urls == [url]


async def test_icone_non_versionnee_rafraichie(image_disk, monkeypatch) -> None:
    url = "https://raw.communitydragon.org/latest/emblem-gold.png"
    await images.download_image(url)
    old = time.time() - images.UNVERSIONED_MAX_AGE_S - 60
    os.utime(images._disk_path(url), (old, old))
    monkeypatch.setattr(images, "_image_cache", type(images._image_cache)())
    await images.download_image(url)
    assert image_disk.urls == [url, url]


async def test_prechargement_champions_objets_sorts(image_disk, monkeypatch) -> None:
    from embeds.utils import Champion

    async def champions():
        return {103: Champion("Ahri", "Ahri"), 1: Champion("Annie", "Annie")}

    async def version():
        return "14.6.1"

    async def items(v):
        assert v == "14.6.1"
        return [1001, 3031]

    monkeypatch.setattr(images.utils, "get_champions", champions)
    monkeypatch.setattr(images.utils, "get_ddragon_version", version)
    monkeypatch.setattr(images.utils, "get_item_ids", items)
    spells = len(images.SUMMONER_SPELL_DDRAGON)
    assert await images.prefetch_icons() == 2 + 2 + spells
    assert await images.prefetch_icons() == 0  # déjà sur disque
    urls = image_disk.urls
    assert len(urls) == 4 + spells
    assert any(u.endswith("/14.6.1/img/item/3031.png") for u in urls)
    assert any(u.endswith("/14.6.1/img/spell/SummonerFlash.png") for u in urls)

    # Une carte de partie qui affiche ces objets ne télécharge plus rien
    monkeypatch.setattr(images, "_image_cache", type(images._image_cache)())
    await images.download_image("https://ddragon.leagueoflegends.com/cdn/14.6.1/img/item/3031.png")
    assert len(image_disk.urls) == 4 + spells


async def test_liste_des_objets(monkeypatch) -> None:
    from embeds import utils

    class Resp:
        status = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def json(self):
            return {"data": {"3031": {}, "1001": {}, "bizarre": {}}}

    class Session:
        def get(self, url):
            assert url.endswith("/14.6.1/data/en_US/item.json")
            return Resp()

    monkeypatch.setattr(utils, "get_session", lambda: Session())
    assert await utils.get_item_ids("14.6.1") == [1001, 3031]


def test_vieilles_icones_supprimees(tmp_path) -> None:
    directory = tmp_path / "images"
    directory.mkdir()
    old, recent = directory / "old.img", directory / "recent.img"
    old.write_bytes(b"x")
    recent.write_bytes(b"x")
    past = time.time() - images.DISK_MAX_AGE_S - 60
    os.utime(old, (past, past))
    images.configure_disk_cache(directory)
    assert not old.exists() and recent.exists()
    images.configure_disk_cache(None)
