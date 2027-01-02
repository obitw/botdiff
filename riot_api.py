"""Client asynchrone pour l'API Riot Games.

Respecte les limites de débit de la clé (fenêtres glissantes) et gère les
réponses 429 en attendant le délai du header Retry-After.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import aiohttp

import audit
from disk_cache import DiskCache
from models import LiveGame, Match, PlayerRef

logger = logging.getLogger("botdiff.riot_api")

ACCOUNT_V1_URL = (
    "https://{region}.api.riotgames.com/riot/account/v1/accounts/by-riot-id/{game_name}/{tag_line}"
)
ACCOUNT_V1_PUUID_URL = "https://{region}.api.riotgames.com/riot/account/v1/accounts/by-puuid/{puuid}"
ACCOUNT_V1_ACTIVE_REGION_URL = (
    "https://{region}.api.riotgames.com/riot/account/v1/region/by-game/lol/by-puuid/{puuid}"
)
SUMMONER_V4_URL = "https://{platform}.api.riotgames.com/lol/summoner/v4/summoners/by-puuid/{puuid}"
LEAGUE_V4_PUUID_URL = "https://{platform}.api.riotgames.com/lol/league/v4/entries/by-puuid/{puuid}"
MATCH_V5_IDS_URL = "https://{region}.api.riotgames.com/lol/match/v5/matches/by-puuid/{puuid}/ids"
MATCH_V5_DETAIL_URL = "https://{region}.api.riotgames.com/lol/match/v5/matches/{match_id}"
SPECTATOR_V5_URL = "https://{platform}.api.riotgames.com/lol/spectator/v5/active-games/by-summoner/{puuid}"

# Limites d'une clé de développement : 20 requêtes / 1 s et 100 requêtes / 2 min.
DEFAULT_RATE_LIMITS: list[tuple[int, float]] = [(20, 1.0), (100, 120.0)]

# Serveur de jeu (platform) → région de routage de Match-V5.
PLATFORM_REGIONS = {
    "euw1": "europe", "eun1": "europe", "tr1": "europe", "ru": "europe", "me1": "europe",
    "na1": "americas", "br1": "americas", "la1": "americas", "la2": "americas",
    "kr": "asia", "jp1": "asia",
    "oc1": "sea", "ph2": "sea", "sg2": "sea", "th2": "sea", "tw2": "sea", "vn2": "sea",
}  # fmt: skip
# Account-V1 n'existe pas sur "sea" : on passe par "asia".
ACCOUNT_REGIONS = {"sea": "asia"}


def region_for_platform(platform: str) -> str:
    """Région de routage correspondant à un serveur de jeu (ex : euw1 → europe)."""
    try:
        return PLATFORM_REGIONS[platform.lower()]
    except KeyError:
        known = ", ".join(sorted(PLATFORM_REGIONS))
        raise ValueError(f"Serveur inconnu : {platform!r} (valeurs possibles : {known})") from None


def platform_of_match(match_id: str) -> str | None:
    """Serveur d'une partie, d'après le préfixe de son ID (KR_123 → kr), ou None s'il est inconnu."""
    prefix = match_id.split("_", 1)[0].lower()
    return prefix if prefix in PLATFORM_REGIONS else None


_RETRY = object()  # sentinelle interne : la requête doit être retentée

_ENDPOINTS = (
    ("/riot/account/v1/accounts/by-riot-id/", "account-v1 by-riot-id"),
    ("/riot/account/v1/accounts/by-puuid/", "account-v1 by-puuid"),
    ("/riot/account/v1/region/", "account-v1 region"),
    ("/lol/summoner/v4/", "summoner-v4"),
    ("/lol/league/v4/", "league-v4"),
    ("/lol/spectator/v5/", "spectator-v5"),
)


def endpoint_name(url: str) -> str:
    """Nom stable d'un endpoint Riot (sans identifiants), pour les statistiques."""
    path = url.split("://", 1)[-1].split("/", 1)[-1]
    path = "/" + path.split("?", 1)[0]
    for prefix, name in _ENDPOINTS:
        if path.startswith(prefix):
            return name
    if path.startswith("/lol/match/v5/matches/"):
        return "match-v5 ids" if path.endswith("/ids") else "match-v5 match"
    return "/".join(path.strip("/").split("/")[:3]) or "?"


class RiotStats:
    """Compteurs d'utilisation de l'API Riot, publiés puis remis à zéro à chaque `snapshot()`.

    Les en-têtes de Riot donnent la limite de la clé et sa consommation courante :
    X-App-Rate-Limit "20:1,100:120" et X-App-Rate-Limit-Count "3:1,45:120" (idem par méthode).
    """

    def __init__(self) -> None:
        self.app_limit: str | None = None
        self.app_count: str | None = None
        self.method: dict[str, dict[str, str | None]] = {}
        self._reset()

    def _reset(self) -> None:
        self.started = time.monotonic()
        self.requests = 0
        self.status: dict[str, int] = {}
        self.endpoints: dict[str, dict[str, Any]] = {}
        self.limiter_wait_s = 0.0
        self.retry_after_s = 0
        self.limit_types: dict[str, int] = {}
        # Requêtes Riot évitées grâce aux caches, en tout et par origine :
        # match_memory / match_disk (détail d'une partie), match_shared (demande simultanée de la même
        # partie), account (Riot ID → PUUID), recent (liste de parties, rang ou profil réutilisés).
        self.cache_saved = 0
        self.cache_by: dict[str, int] = {}

    def saved(self, kind: str) -> None:
        """Une requête Riot évitée par un cache."""
        self.cache_saved += 1
        self.cache_by[kind] = self.cache_by.get(kind, 0) + 1

    def record(self, endpoint: str, status: int, ms: float, headers: Any = None) -> None:
        self.requests += 1
        key = str(status)
        self.status[key] = self.status.get(key, 0) + 1
        ep = self.endpoints.setdefault(endpoint, {"n": 0, "errors": 0, "ms_total": 0.0})
        ep["n"] += 1
        ep["ms_total"] += ms
        if status != 200:
            ep["errors"] += 1
        if headers is None:
            return
        if headers.get("X-App-Rate-Limit"):
            self.app_limit = headers.get("X-App-Rate-Limit")
            self.app_count = headers.get("X-App-Rate-Limit-Count")
        if headers.get("X-Method-Rate-Limit"):
            self.method[endpoint] = {
                "limit": headers.get("X-Method-Rate-Limit"),
                "count": headers.get("X-Method-Rate-Limit-Count"),
            }
        if status == 429:
            kind = headers.get("X-Rate-Limit-Type", "service")
            self.limit_types[kind] = self.limit_types.get(kind, 0) + 1
            try:
                self.retry_after_s += int(headers.get("Retry-After", 0))
            except ValueError:
                pass

    def snapshot(self) -> dict[str, Any]:
        """Statistiques depuis le dernier appel, puis remise à zéro (les limites connues sont gardées)."""
        payload = {
            "window_s": round(time.monotonic() - self.started),
            "requests": self.requests,
            "status": self.status,
            "endpoints": {
                name: {"n": e["n"], "errors": e["errors"], "avg_ms": round(e["ms_total"] / e["n"])}
                for name, e in self.endpoints.items()
            },
            "app_limit": self.app_limit,
            "app_count": self.app_count,
            "method": self.method,
            "limiter_wait_s": round(self.limiter_wait_s, 1),
            "retry_after_s": self.retry_after_s,
            "rate_limited": self.limit_types,
            "cache_saved": self.cache_saved,
            "cache_by": self.cache_by,
        }
        self._reset()
        return payload


class RiotAPIError(Exception):
    """Erreur renvoyée par l'API Riot (status 0 = erreur réseau)."""

    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(f"Riot API {status}: {message}")


def parse_rate_limits(spec: str) -> list[tuple[int, float]]:
    """Parse "20:1,100:120" en [(20, 1.0), (100, 120.0)]."""
    limits = []
    for part in spec.split(","):
        count, window = part.strip().split(":")
        limits.append((int(count), float(window)))
    return limits


class RateLimiter:
    """Limiteur à fenêtres glissantes : attend tant qu'une limite est atteinte."""

    def __init__(self, limits: list[tuple[int, float]]) -> None:
        self.limits = limits
        self._calls: deque[float] = deque()
        self._lock = asyncio.Lock()
        self._max_window = max((w for _, w in limits), default=0.0)

    def load(self) -> float:
        """Part déjà utilisée de la limite la plus proche : 0 (rien) à 1 (pleine)."""
        now = time.monotonic()
        shares = (sum(now - t < window for t in self._calls) / limit for limit, window in self.limits)
        return max(shares, default=0.0)

    async def acquire(self) -> float:
        """Attend une place dans les fenêtres ; renvoie le temps attendu (secondes)."""
        waited = 0.0
        async with self._lock:
            while True:
                now = time.monotonic()
                while self._calls and now - self._calls[0] >= self._max_window:
                    self._calls.popleft()
                wait = 0.0
                for limit, window in self.limits:
                    recent = [t for t in self._calls if now - t < window]
                    if len(recent) >= limit:
                        # On attend que le plus ancien des `limit` derniers appels sorte de la fenêtre.
                        wait = max(wait, recent[-limit] + window - now)
                if wait <= 0:
                    self._calls.append(now)
                    return waited
                logger.debug("Limite de débit atteinte, pause de %.2fs", wait)
                await asyncio.sleep(wait)
                waited += wait


class RiotAPI:
    """Client asynchrone vers l'API Riot Games."""

    MAX_RETRIES = 3
    TIMEOUT = aiohttp.ClientTimeout(total=15)
    # Une partie terminée ne change plus : les plus récentes en mémoire, toutes sur disque (DiskCache).
    MATCH_CACHE_SIZE = 512
    # Riot ID → PUUID gardé un jour : un pseudo changé puis repris par un autre joueur reste possible.
    ACCOUNT_CACHE_S = 24 * 3600
    # Serveur de jeu d'un compte : redemandé une fois par jour (un joueur peut changer de serveur).
    # S'il n'a pas pu être lu, le serveur par défaut sert un moment, puis on redemande.
    PLATFORM_CACHE_S = 24 * 3600
    PLATFORM_RETRY_S = 10 * 60

    def __init__(
        self,
        api_key: str,
        region: str = "europe",
        rate_limits: list[tuple[int, float]] | None = None,
        disk: DiskCache | None = None,
        platform: str = "euw1",
    ) -> None:
        self.api_key = api_key
        self.disk = disk
        # Serveur par défaut (RIOT_PLATFORM) : quand celui d'un compte n'a pas pu être lu.
        self.platform = platform
        self.region = region
        self.account_region = ACCOUNT_REGIONS.get(region, region)
        self._platforms: dict[str, tuple[float, str]] = {}  # puuid → (expiration, serveur)
        self._platform_pending: dict[str, asyncio.Future[str]] = {}
        self.limiter = RateLimiter(DEFAULT_RATE_LIMITS if rate_limits is None else rate_limits)
        self.stats = RiotStats()
        # Données récentes réutilisables par les commandes (alimentées aussi par la boucle de suivi)
        self._ids_cache: dict[str, tuple[float, list[str], float]] = {}  # (instant, ids, nb couverts)
        self._ttl_cache: dict[tuple[str, ...], tuple[float, Any]] = {}
        self._session: aiohttp.ClientSession | None = None
        self._match_cache: OrderedDict[str, Match] = OrderedDict()
        self._match_pending: dict[str, asyncio.Future[Match]] = {}

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self.TIMEOUT)
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    # ── Requête générique ───────────────────────────────────
    async def _request(self, url: str, params: dict[str, Any] | None = None) -> Any:
        session = await self._get_session()
        headers = {"X-Riot-Token": self.api_key}

        endpoint = endpoint_name(url)
        for attempt in range(1, self.MAX_RETRIES + 1):
            waited = await self.limiter.acquire()
            self.stats.limiter_wait_s += waited
            audit.add_phase("limiter", waited * 1000)
            started = time.monotonic()
            try:
                with audit.waiting("riot"):
                    result = await self._get_once(session, url, headers, params, attempt)
            except (TimeoutError, aiohttp.ClientError) as exc:
                self.stats.record(endpoint, 0, (time.monotonic() - started) * 1000)
                raise RiotAPIError(0, f"Erreur réseau : {exc!r}") from exc
            if result is not _RETRY:
                return result

        raise RiotAPIError(429, "Rate-limit toujours actif après plusieurs tentatives.")

    async def _get_once(
        self,
        session: aiohttp.ClientSession,
        url: str,
        headers: dict[str, str],
        params: dict[str, Any] | None,
        attempt: int,
    ) -> Any:
        started = time.monotonic()
        async with session.get(url, headers=headers, params=params) as resp:
            self.stats.record(
                endpoint_name(url), resp.status, (time.monotonic() - started) * 1000, resp.headers
            )
            if resp.status == 200:
                return await resp.json()
            if resp.status == 429:
                retry_after = int(resp.headers.get("Retry-After", 5))
                logger.warning(
                    "Rate-limité par Riot (429). Pause de %ds (tentative %d/%d)",
                    retry_after,
                    attempt,
                    self.MAX_RETRIES,
                )
                await asyncio.sleep(retry_after)
                return _RETRY
            raise RiotAPIError(resp.status, await resp.text())

    # ── Account-V1 ──────────────────────────────────────────
    async def get_player(self, game_name: str, tag_line: str) -> PlayerRef:
        """Compte de ce Riot ID, avec son nom exact (casse et espaces), quoi qu'on ait tapé."""
        if self.disk and (known := self.disk.get_player(game_name, tag_line, self.ACCOUNT_CACHE_S)):
            self.stats.saved("account")
            return known
        url = ACCOUNT_V1_URL.format(
            region=self.account_region,
            game_name=quote(game_name, safe=""),
            tag_line=quote(tag_line, safe=""),
        )
        data = await self._request(url)
        player = PlayerRef(data.get("gameName") or game_name, data.get("tagLine") or tag_line, data["puuid"])
        if self.disk:
            self.disk.put_player(game_name, tag_line, player)
        return player

    async def get_account_by_puuid(self, puuid: str) -> dict[str, Any]:
        url = ACCOUNT_V1_PUUID_URL.format(region=self.account_region, puuid=puuid)
        return await self._request(url)

    async def get_active_region(self, puuid: str) -> dict[str, Any]:
        """Serveur LoL sur lequel le compte joue ({"puuid", "game", "region": "euw1"})."""
        url = ACCOUNT_V1_ACTIVE_REGION_URL.format(region=self.account_region, puuid=puuid)
        return await self._request(url)

    # ── Serveur de jeu d'un compte ──────────────────────────
    async def platform_of(self, puuid: str) -> str:
        """Serveur de jeu du compte (euw1, kr…), détecté par Riot ; le serveur par défaut si inconnu.

        Gardé un jour en mémoire et sur disque ; les demandes simultanées partagent une requête.
        """
        hit = self._platforms.get(puuid)
        if hit and time.monotonic() < hit[0]:
            return hit[1]
        if self.disk and (platform := self.disk.get(f"platform:{puuid}")) in PLATFORM_REGIONS:
            self._platforms[puuid] = (time.monotonic() + self.PLATFORM_CACHE_S, platform)
            return platform
        pending = self._platform_pending.get(puuid)
        if pending is None:
            pending = asyncio.ensure_future(self._fetch_platform(puuid))
            self._platform_pending[puuid] = pending
        return await asyncio.shield(pending)

    async def _fetch_platform(self, puuid: str) -> str:
        try:
            try:
                platform = str((await self.get_active_region(puuid)).get("region", "")).lower()
            except RiotAPIError as exc:
                platform, error = "", exc
            else:
                error = None
            if platform in PLATFORM_REGIONS:
                ttl = self.PLATFORM_CACHE_S
                if self.disk:
                    self.disk.put(f"platform:{puuid}", platform, ttl)
            else:
                logger.warning(
                    "Serveur du compte %s inconnu (%s) : serveur par défaut %s.",
                    puuid,
                    error or f"réponse {platform!r}",
                    self.platform,
                )
                platform, ttl = self.platform, self.PLATFORM_RETRY_S
            self._platforms[puuid] = (time.monotonic() + ttl, platform)
            return platform
        finally:
            self._platform_pending.pop(puuid, None)

    async def region_of(self, puuid: str) -> str:
        """Région de routage de Match-V5 pour ce compte (europe, americas, asia, sea)."""
        return PLATFORM_REGIONS[await self.platform_of(puuid)]

    # ── Match-V5 ────────────────────────────────────────────
    async def get_match_ids(
        self,
        puuid: str,
        count: int = 5,
        start: int = 0,
        queue: int | None = None,
        start_time: int | None = None,
        end_time: int | None = None,
    ) -> list[str]:
        """`start_time` et `end_time` : parties commencées entre ces deux instants (secondes Unix)."""
        url = MATCH_V5_IDS_URL.format(region=await self.region_of(puuid), puuid=puuid)
        params: dict[str, Any] = {"start": start, "count": count}
        for name, value in (("queue", queue), ("startTime", start_time), ("endTime", end_time)):
            if value is not None:
                params[name] = value
        return await self._request(url, params=params)

    async def get_match_detail(self, match_id: str) -> dict[str, Any]:
        platform = platform_of_match(match_id)
        region = PLATFORM_REGIONS[platform] if platform else self.region
        url = MATCH_V5_DETAIL_URL.format(region=region, match_id=match_id)
        return await self._request(url)

    async def get_match(self, match_id: str) -> Match:
        """Détail d'une partie, depuis le cache si possible.

        Les demandes simultanées d'une même partie partagent une seule requête ;
        les erreurs ne sont pas mises en cache.
        """
        if (match := self._match_cache.get(match_id)) is not None:
            self._match_cache.move_to_end(match_id)
            self.stats.saved("match_memory")
            return match
        pending = self._match_pending.get(match_id)
        if pending is None:
            pending = asyncio.ensure_future(self._fetch_match(match_id))
            self._match_pending[match_id] = pending
        else:
            self.stats.saved("match_shared")
        return await asyncio.shield(pending)

    async def _fetch_match(self, match_id: str) -> Match:
        try:
            match = self._match_from_disk(match_id)
            if match is None:
                data = await self.get_match_detail(match_id)
                match = Match.from_api(data)
                if self.disk:
                    self.disk.put_match(match_id, data)
        finally:
            self._match_pending.pop(match_id, None)
        self._match_cache[match_id] = match
        if len(self._match_cache) > self.MATCH_CACHE_SIZE:
            self._match_cache.popitem(last=False)
        return match

    def known_match(self, match_id: str) -> Match | None:
        """Partie déjà en cache, sans requête."""
        return self._match_cache.get(match_id) or self._match_from_disk(match_id)

    def _match_from_disk(self, match_id: str) -> Match | None:
        if self.disk is None or (data := self.disk.get_match(match_id)) is None:
            return None
        try:
            match = Match.from_api(data)
        except (KeyError, TypeError, ValueError):
            return None  # entrée illisible : on la redemande à Riot (elle sera remplacée)
        self.stats.saved("match_disk")
        return match

    # ── Données récentes en cache ───────────────────────────
    # max_age = 0 : toujours interroger Riot (et mettre à jour le cache) ; c'est le cas de la boucle de suivi.
    # Les commandes passent max_age > 0 et réutilisent ce que la boucle vient de récupérer.

    async def recent_match_ids(self, puuid: str, count: int, max_age: float = 0.0) -> list[str]:
        """Les `count` derniers matchs (du plus récent au plus ancien)."""
        now = time.monotonic()
        hit = self._ids_cache.get(puuid)
        if max_age and hit and now - hit[0] <= max_age and hit[2] >= count:
            self.stats.saved("recent")
            return hit[1][:count]
        ids = await self.get_match_ids(puuid, count=count)
        # Moins de matchs que demandé : la liste est complète, elle répond à toute demande
        covers = len(ids) if len(ids) >= count else math.inf
        known = hit[1] if hit else []
        if covers != math.inf and ids and ids[-1] in known:
            # la nouvelle liste recouvre l'ancienne : on garde les plus anciens déjà connus au-delà
            older = [mid for mid in known[known.index(ids[-1]) + 1 :] if mid not in ids]
            ids = ids + older
            covers = len(ids) if hit[2] != math.inf else math.inf
        self._ids_cache[puuid] = (time.monotonic(), ids, covers)
        return ids[:count]

    async def _cached(self, key: tuple[str, ...], max_age: float, fetch: Callable[[], Awaitable[Any]]) -> Any:
        hit = self._ttl_cache.get(key)
        if max_age and hit and time.monotonic() - hit[0] <= max_age:
            self.stats.saved("recent")
            return hit[1]
        value = await fetch()
        self._ttl_cache[key] = (time.monotonic(), value)
        return value

    async def league_entries(self, puuid: str, max_age: float = 0.0) -> list[dict[str, Any]]:
        """Rangs du compte, demandés à son serveur de jeu."""
        platform = await self.platform_of(puuid)
        return await self._cached(
            ("league", platform, puuid), max_age, lambda: self.get_league_entries_by_puuid(platform, puuid)
        )

    async def summoner(self, puuid: str, max_age: float = 0.0) -> dict[str, Any]:
        platform = await self.platform_of(puuid)
        return await self._cached(
            ("summoner", platform, puuid), max_age, lambda: self.get_summoner_by_puuid(platform, puuid)
        )

    async def ranked_match_ids(self, puuid: str, count: int, queue: int, max_age: float = 0.0) -> list[str]:
        """Les `count` dernières parties d'une file classée."""
        return await self._cached(
            ("ranked_ids", str(queue), str(count), puuid),
            max_age,
            lambda: self.get_match_ids(puuid, count=count, queue=queue),
        )

    async def active_game(self, puuid: str) -> LiveGame | None:
        """Partie en cours du compte, sur son serveur de jeu (None s'il ne joue pas)."""
        return await self.get_active_game(await self.platform_of(puuid), puuid)

    async def get_recent_matches(self, puuid: str, count: int, max_age: float = 0.0) -> list[Match]:
        """Les `count` dernières parties d'un joueur (celles en erreur sont ignorées)."""
        match_ids = await self.recent_match_ids(puuid, count, max_age)
        results = await asyncio.gather(*(self.get_match(mid) for mid in match_ids), return_exceptions=True)
        matches = []
        for mid, res in zip(match_ids, results, strict=True):
            if isinstance(res, BaseException):
                logger.warning("Impossible de récupérer le match %s : %s", mid, res)
            else:
                matches.append(res)
        return matches

    # ── Summoner-V4 / League-V4 ─────────────────────────────
    async def get_summoner_by_puuid(self, platform: str, puuid: str) -> dict[str, Any]:
        url = SUMMONER_V4_URL.format(platform=platform, puuid=puuid)
        return await self._request(url)

    async def get_league_entries_by_puuid(self, platform: str, puuid: str) -> list[dict[str, Any]]:
        url = LEAGUE_V4_PUUID_URL.format(platform=platform, puuid=puuid)
        return await self._request(url)

    # ── Spectator-V5 ────────────────────────────────────────
    async def get_active_game(self, platform: str, puuid: str) -> LiveGame | None:
        """Partie en cours du joueur, ou None s'il ne joue pas (Riot répond 404)."""
        url = SPECTATOR_V5_URL.format(platform=platform, puuid=puuid)
        try:
            return LiveGame.from_api(await self._request(url))
        except RiotAPIError as exc:
            if exc.status == 404:
                return None
            raise
