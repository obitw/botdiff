"""Tests du client Riot contre un vrai serveur HTTP local (aiohttp)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import aiohttp
import pytest
from aiohttp import web

import riot_api
from disk_cache import DiskCache
from riot_api import RateLimiter, RiotAPI, RiotAPIError, parse_rate_limits, region_for_platform

from .conftest import FakeRiot


@pytest.fixture
async def server() -> Any:
    state: dict[str, Any] = {"rl_hits": 0, "paths": []}

    async def handler(request: web.Request) -> web.StreamResponse:
        path = request.raw_path.split("?")[0]
        state["paths"].append(path)
        state["token"] = request.headers.get("X-Riot-Token")
        state["query"] = dict(request.query)
        if "/accounts/by-riot-id/" in path:
            return web.json_response({"puuid": "PUUID-123"})
        if "/accounts/by-puuid/" in path:
            return web.json_response({"gameName": "Alice", "tagLine": "EUW"})
        if path == "/ok":
            return web.json_response({"ok": True})
        if path == "/rate-limited-twice":
            state["rl_hits"] += 1
            if state["rl_hits"] <= 2:
                return web.Response(status=429, headers={"Retry-After": "0"})
            return web.json_response({"hits": state["rl_hits"]})
        if path == "/rate-limited-forever":
            return web.Response(status=429, headers={"Retry-After": "0"})
        if path == "/not-found":
            return web.Response(status=404, text="Data not found")
        if path == "/slow":
            await asyncio.sleep(2)
            return web.json_response({})
        return web.Response(status=500, text="boom")

    app = web.Application()
    app.router.add_route("GET", "/{tail:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
    state["base"] = f"http://127.0.0.1:{port}"
    yield state
    await runner.cleanup()


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(RiotAPI, "TIMEOUT", aiohttp.ClientTimeout(total=0.5))
    c = RiotAPI("KEY", region="europe")
    yield c
    await c.close()


async def test_succes_avec_token_et_params(server, client) -> None:
    data = await client._request(server["base"] + "/ok", params={"count": 5})
    assert data == {"ok": True}
    assert server["token"] == "KEY"
    assert server["query"] == {"count": "5"}


async def test_429_puis_succes(server, client) -> None:
    data = await client._request(server["base"] + "/rate-limited-twice")
    assert data == {"hits": 3}


async def test_429_permanent(server, client) -> None:
    with pytest.raises(RiotAPIError) as exc:
        await client._request(server["base"] + "/rate-limited-forever")
    assert exc.value.status == 429


@pytest.mark.parametrize("path, status", [("/not-found", 404), ("/server-error", 500)])
async def test_erreurs_http(server, client, path, status) -> None:
    with pytest.raises(RiotAPIError) as exc:
        await client._request(server["base"] + path)
    assert exc.value.status == status


async def test_timeout_converti_en_riot_api_error(server, client) -> None:
    with pytest.raises(RiotAPIError) as exc:
        await client._request(server["base"] + "/slow")
    assert exc.value.status == 0


async def test_serveur_injoignable_converti_en_riot_api_error(client) -> None:
    with pytest.raises(RiotAPIError) as exc:
        await client._request("http://127.0.0.1:1/x")
    assert exc.value.status == 0


async def test_get_player_encode_le_riot_id(server, client, monkeypatch) -> None:
    monkeypatch.setattr(
        riot_api,
        "ACCOUNT_V1_URL",
        server["base"] + "/riot/account/v1/accounts/by-riot-id/{game_name}/{tag_line}",
    )
    assert (await client.get_player("Héro/Test ?", "EU W")).puuid == "PUUID-123"
    assert server["paths"][-1] == ("/riot/account/v1/accounts/by-riot-id/H%C3%A9ro%2FTest%20%3F/EU%20W")


async def test_get_account_by_puuid(server, client, monkeypatch) -> None:
    monkeypatch.setattr(
        riot_api,
        "ACCOUNT_V1_PUUID_URL",
        server["base"] + "/riot/account/v1/accounts/by-puuid/{puuid}",
    )
    assert await client.get_account_by_puuid("P") == {"gameName": "Alice", "tagLine": "EUW"}


async def test_get_recent_matches_ignore_les_matchs_en_erreur(server, client, monkeypatch) -> None:
    async def ids(puuid, count=5, **_):
        return ["EUW1_1", "EUW1_2", "EUW1_3"][:count]

    async def detail(match_id):
        if match_id == "EUW1_2":
            raise RiotAPIError(500, "boom")
        return {
            "metadata": {"matchId": match_id},
            "info": {"queueId": 420, "gameDuration": 1800, "participants": []},
        }

    monkeypatch.setattr(client, "get_match_ids", ids)
    monkeypatch.setattr(client, "get_match_detail", detail)
    matches = await client.get_recent_matches("P", 3)
    assert [m.match_id for m in matches] == ["EUW1_1", "EUW1_3"]


# ── Limiteur de débit ───────────────────────────────────────
def test_parse_rate_limits() -> None:
    assert parse_rate_limits("20:1, 100:120") == [(20, 1.0), (100, 120.0)]
    with pytest.raises(ValueError):
        parse_rate_limits("20")


async def test_limiteur_attend_quand_la_limite_est_atteinte() -> None:
    limiter = RateLimiter([(3, 0.3)])
    start = time.monotonic()
    for _ in range(3):
        await limiter.acquire()
    assert time.monotonic() - start < 0.1  # les 3 premiers passent tout de suite
    await limiter.acquire()  # le 4e attend que le 1er sorte de la fenêtre
    assert time.monotonic() - start >= 0.29


async def test_limiteur_plusieurs_fenetres() -> None:
    limiter = RateLimiter([(10, 0.05), (4, 0.3)])
    start = time.monotonic()
    for _ in range(5):
        await limiter.acquire()
    # La fenêtre la plus stricte (4 / 0.3 s) impose l'attente.
    assert time.monotonic() - start >= 0.29


async def test_limiteur_appels_concurrents() -> None:
    limiter = RateLimiter([(2, 0.2)])
    start = time.monotonic()
    stamps = []

    async def call() -> None:
        await limiter.acquire()
        stamps.append(time.monotonic() - start)

    await asyncio.gather(*(call() for _ in range(5)))
    stamps.sort()
    # 2 tout de suite, 2 après ~0.2 s, 1 après ~0.4 s.
    assert stamps[1] < 0.1 and stamps[2] >= 0.19 and stamps[4] >= 0.39


async def test_le_client_passe_par_le_limiteur(server, monkeypatch) -> None:
    c = RiotAPI("KEY", rate_limits=[(2, 0.3)])
    start = time.monotonic()
    for _ in range(3):
        await c._request(server["base"] + "/ok")
    await c.close()
    assert time.monotonic() - start >= 0.29


# ── Serveur → région ────────────────────────────────────────
@pytest.mark.parametrize(
    "platform, region",
    [("euw1", "europe"), ("EUN1", "europe"), ("na1", "americas"), ("kr", "asia"), ("vn2", "sea")],
)
def test_region_for_platform(platform, region) -> None:
    assert region_for_platform(platform) == region


def test_region_for_platform_inconnue() -> None:
    with pytest.raises(ValueError, match="Serveur inconnu"):
        region_for_platform("euw")


def test_account_v1_jamais_sur_sea() -> None:
    assert RiotAPI("K", region="europe").account_region == "europe"
    assert RiotAPI("K", region="sea").account_region == "asia"


# ── Cache des parties ───────────────────────────────────────
async def test_partie_en_cache_une_seule_requete() -> None:
    riot = FakeRiot()
    first = await riot.get_match("EUW1_200")
    again = await riot.get_match("EUW1_200")
    await riot.get_recent_matches("puuid-A", 1)  # EUW1_100, pas encore en cache
    await riot.get_recent_matches("puuid-A", 1)

    assert again is first
    assert riot.calls["match_detail"] == 2


async def test_demandes_simultanees_partagent_la_requete() -> None:
    riot = FakeRiot()
    results = await asyncio.gather(*(riot.get_match("EUW1_200") for _ in range(5)))

    assert riot.calls["match_detail"] == 1
    assert all(m is results[0] for m in results)


async def test_erreur_non_mise_en_cache() -> None:
    riot = FakeRiot()
    for _ in range(2):
        with pytest.raises(RiotAPIError):
            await riot.get_match("EUW1_999")

    assert riot.calls["match_detail"] == 2


async def test_cache_limite_en_taille(monkeypatch) -> None:
    riot = FakeRiot()
    monkeypatch.setattr(riot, "MATCH_CACHE_SIZE", 2)
    for match_id in ("EUW1_100", "EUW1_200", "EUW1_300"):
        await riot.get_match(match_id)
    await riot.get_match("EUW1_100")  # le plus ancien a été évincé

    assert riot.calls["match_detail"] == 4


# ── Statistiques d'utilisation (ligne RIOT du journal) ─────
@pytest.mark.parametrize(
    "url, name",
    [
        (
            "https://europe.api.riotgames.com/riot/account/v1/accounts/by-riot-id/A/EUW",
            "account-v1 by-riot-id",
        ),
        ("https://europe.api.riotgames.com/riot/account/v1/accounts/by-puuid/p", "account-v1 by-puuid"),
        ("https://euw1.api.riotgames.com/lol/league/v4/entries/by-puuid/p", "league-v4"),
        ("https://europe.api.riotgames.com/lol/match/v5/matches/by-puuid/p/ids?count=5", "match-v5 ids"),
        ("https://europe.api.riotgames.com/lol/match/v5/matches/EUW1_1", "match-v5 match"),
        ("https://europe.api.riotgames.com/lol/match/v5/matches/EUW1_1/timeline", "match-v5 timeline"),
    ],
)
def test_endpoint_name(url, name) -> None:
    assert riot_api.endpoint_name(url) == name


def test_stats_quotas_et_remise_a_zero() -> None:
    stats = riot_api.RiotStats()
    headers = {
        "X-App-Rate-Limit": "20:1,100:120",
        "X-App-Rate-Limit-Count": "3:1,45:120",
        "X-Method-Rate-Limit": "2000:10",
        "X-Method-Rate-Limit-Count": "7:10",
    }
    stats.record("match-v5 match", 200, 120.0, headers)
    stats.record("match-v5 match", 404, 80.0, {})
    stats.record("league-v4", 429, 50.0, {"Retry-After": "3", "X-Rate-Limit-Type": "application"})
    snap = stats.snapshot()
    assert snap["requests"] == 3 and snap["status"] == {"200": 1, "404": 1, "429": 1}
    assert snap["endpoints"]["match-v5 match"] == {"n": 2, "errors": 1, "avg_ms": 100}
    assert (snap["app_limit"], snap["app_count"]) == ("20:1,100:120", "3:1,45:120")
    assert snap["method"]["match-v5 match"] == {"limit": "2000:10", "count": "7:10"}
    assert snap["rate_limited"] == {"application": 1} and snap["retry_after_s"] == 3
    again = stats.snapshot()
    assert again["requests"] == 0 and again["app_limit"] == "20:1,100:120"  # les quotas connus restent


async def test_requetes_comptees(server, client) -> None:
    await client._request(server["base"] + "/ok")
    with pytest.raises(RiotAPIError):
        await client._request(server["base"] + "/not-found")
    snap = client.stats.snapshot()
    assert snap["requests"] == 2 and snap["status"] == {"200": 1, "404": 1}


async def test_attente_du_limiteur_comptee(server) -> None:
    c = RiotAPI("KEY", rate_limits=[(1, 0.2)])
    try:
        await c._request(server["base"] + "/ok")
        await c._request(server["base"] + "/ok")
        assert c.stats.snapshot()["limiter_wait_s"] >= 0.1
    finally:
        await c.close()


async def test_appels_riot_comptes_dans_la_commande_en_cours(server, client) -> None:
    from audit import _phases

    phases: dict = {}
    _phases.set(phases)
    await client._request(server["base"] + "/ok")
    assert phases["riot_calls"] == 1 and phases["riot_ms"] >= 0 and "limiter_ms" in phases


# ── Compteur des requêtes évitées ───────────────────────────
async def test_requetes_evitees_comptees_par_origine() -> None:
    riot = FakeRiot()
    await riot.get_match("EUW1_200")  # demandée à Riot : pas comptée
    await riot.get_match("EUW1_200")  # mémoire
    await asyncio.gather(riot.get_match("EUW1_100"), riot.get_match("EUW1_100"))  # 1 requête partagée
    await riot.recent_match_ids("puuid-A", 1)
    await riot.recent_match_ids("puuid-A", 1, max_age=60)  # liste réutilisée
    await riot.league_entries("puuid-A", 60)
    await riot.league_entries("puuid-A", 60)  # rang réutilisé
    await riot.league_entries("puuid-A")  # boucle de suivi : toujours redemandé, pas compté

    snap = riot.stats.snapshot()
    assert snap["cache_by"] == {"match_memory": 1, "match_shared": 1, "recent": 2}
    assert snap["cache_saved"] == 4
    assert riot.stats.snapshot()["cache_saved"] == 0  # remis à zéro à chaque ligne RIOT


# ── Serveur de jeu de chaque compte ─────────────────────────
def fake_requests(client: RiotAPI, monkeypatch, region: Any = "kr") -> list[str]:
    """Remplace les requêtes HTTP ; le serveur actif renvoyé est `region` (une exception est levée)."""
    urls: list[str] = []

    async def request(url, params=None):
        urls.append(url)
        if "/region/by-game/" in url:
            if isinstance(region, Exception):
                raise region
            return {"puuid": "P", "game": "lol", "region": region}
        if "/ids" in url:
            return ["KR_1"]
        if "/spectator/" in url:
            raise RiotAPIError(404, "Data not found")  # pas en partie
        return []

    monkeypatch.setattr(client, "_request", request)
    return urls


async def test_requetes_envoyees_au_serveur_du_compte(monkeypatch) -> None:
    client = RiotAPI("K", rate_limits=[])  # serveur par défaut : euw1
    urls = fake_requests(client, monkeypatch, region="KR")  # casse ignorée

    await client.league_entries("P")
    await client.summoner("P")
    await client.active_game("P")
    await client.get_match_ids("P")
    await client.get_match_detail("KR_1")
    await client.get_match_detail("NA1_2")

    assert urls == [
        "https://europe.api.riotgames.com/riot/account/v1/region/by-game/lol/by-puuid/P",  # une seule fois
        "https://kr.api.riotgames.com/lol/league/v4/entries/by-puuid/P",
        "https://kr.api.riotgames.com/lol/summoner/v4/summoners/by-puuid/P",
        "https://kr.api.riotgames.com/lol/spectator/v5/active-games/by-summoner/P",
        "https://asia.api.riotgames.com/lol/match/v5/matches/by-puuid/P/ids",
        "https://asia.api.riotgames.com/lol/match/v5/matches/KR_1",
        "https://americas.api.riotgames.com/lol/match/v5/matches/NA1_2",
    ]


@pytest.mark.parametrize("answer", [RiotAPIError(403, "Forbidden"), "xx9", ""])
async def test_serveur_inconnu_serveur_par_defaut_puis_redemande(monkeypatch, answer) -> None:
    client = RiotAPI("K", rate_limits=[], platform="na1", region="americas")
    urls = fake_requests(client, monkeypatch, region=answer)

    assert await client.platform_of("P") == "na1"
    assert await client.platform_of("P") == "na1"
    assert len(urls) == 1  # pas redemandé à chaque appel…

    client._platforms["P"] = (0.0, "na1")  # délai écoulé
    await client.platform_of("P")
    assert len(urls) == 2  # …mais un peu plus tard


async def test_serveur_garde_sur_disque_et_partage(tmp_path, monkeypatch) -> None:
    disk = DiskCache(tmp_path / "cache.db")
    client = RiotAPI("K", rate_limits=[], disk=disk)
    urls = fake_requests(client, monkeypatch, region="jp1")

    assert await asyncio.gather(client.platform_of("P"), client.platform_of("P")) == ["jp1", "jp1"]
    assert len(urls) == 1  # demandes simultanées : une requête

    restarted = RiotAPI("K", rate_limits=[], disk=disk)
    restarted_urls = fake_requests(restarted, monkeypatch, region="euw1")
    assert await restarted.platform_of("P") == "jp1"  # relu sur disque après un redémarrage
    assert restarted_urls == []
    disk.close()


def test_serveur_d_une_partie() -> None:
    assert riot_api.platform_of_match("EUW1_7") == "euw1"
    assert riot_api.platform_of_match("KR_7") == "kr"
    assert riot_api.platform_of_match("XX_7") is None
