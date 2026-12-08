"""Opérations partagées entre les commandes slash et les boutons."""

from __future__ import annotations

import asyncio
import logging

import discord

from embeds.champion import PlayerAverages, build_champion_embed, main_position
from embeds.history import build_history_embed
from embeds.profile import build_profile_embed
from embeds.utils import Champion
from i18n import DEFAULT_LANGUAGE, t
from lolalytics import Lolalytics, LolalyticsError
from models import NORMAL_SR_QUEUES, QUEUE_RANKED_SOLO, Match, PlayerRef, match_sort_key
from ranks import find_solo_queue
from riot_api import RiotAPI, RiotAPIError

logger = logging.getLogger("botdiff.services")

PROFILE_MATCH_COUNT = 10
# Âge maximal des données Riot réutilisées par les commandes (la boucle de suivi les rafraîchit toutes les 2 min)
COMMAND_CACHE_S = 150
HISTORY_MATCH_COUNT = 5
CHAMPION_MATCH_COUNT = 20  # parties parcourues par /champion (de la file choisie)
CHAMPION_QUEUE_RANKED = "ranked"  # classées Solo/Duo (par défaut)
CHAMPION_QUEUE_NORMAL = "normal"  # normales de la Faille de l'invocateur

Message = tuple[list[discord.Embed], list[discord.File], discord.ui.View]


class UserFacingError(Exception):
    """Erreur montrée à l'utilisateur : clé de message (voir i18n) et ses paramètres."""

    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params

    def message(self, lang: str) -> str:
        return t(lang, self.key, **self.params)


def user_error_message(exc: BaseException, lang: str = DEFAULT_LANGUAGE) -> str:
    """Message d'erreur lisible pour Discord (sans détail technique)."""
    if isinstance(exc, UserFacingError):
        return f"❌ {exc.message(lang)}"
    if isinstance(exc, RiotAPIError):
        if exc.status == 404:
            return t(lang, "error_not_found")
        if exc.status in (401, 403):
            return t(lang, "error_api_key")
        if exc.status == 429:
            return t(lang, "error_rate_limit")
        if exc.status == 0:
            return t(lang, "error_no_response")
        return t(lang, "error_unavailable")
    return t(lang, "error_internal")


async def resolve_player(riot: RiotAPI, riot_id: str, tag: str) -> PlayerRef:
    puuid = await riot.get_puuid(riot_id, tag)
    return PlayerRef(riot_id, tag, puuid)


async def player_from_puuid(riot: RiotAPI, puuid: str) -> PlayerRef:
    """Riot ID actuel d'un PUUID (suit les changements de pseudo)."""
    account = await riot.get_account_by_puuid(puuid)
    return PlayerRef(account.get("gameName", "?"), account.get("tagLine", "?"), puuid)


async def load_profile(
    riot: RiotAPI, platform: str, player: PlayerRef, lang: str = DEFAULT_LANGUAGE
) -> Message:
    summoner, league_entries, matches = await asyncio.gather(
        riot.summoner(platform, player.puuid, COMMAND_CACHE_S),
        riot.league_entries(platform, player.puuid, COMMAND_CACHE_S),
        riot.get_recent_matches(player.puuid, PROFILE_MATCH_COUNT, COMMAND_CACHE_S),
    )
    embed, files, view = await build_profile_embed(player, summoner, league_entries, matches, lang)
    return [embed], files, view


async def load_history(riot: RiotAPI, player: PlayerRef, lang: str = DEFAULT_LANGUAGE) -> Message:
    matches = await riot.get_recent_matches(player.puuid, HISTORY_MATCH_COUNT, COMMAND_CACHE_S)
    if not matches:
        raise UserFacingError("no_recent_games", player=player.display)
    return await build_history_embed(player, matches, lang)


async def _fetch_matches(riot: RiotAPI, match_ids: list[str]) -> list[Match]:
    """Détails des matchs, dans l'ordre ; ceux qu'on n'arrive pas à récupérer sont ignorés."""
    results = await asyncio.gather(*(riot.get_match(mid) for mid in match_ids), return_exceptions=True)
    matches = []
    for mid, match in zip(match_ids, results, strict=True):
        if isinstance(match, BaseException):
            logger.warning("Impossible de récupérer le match %s : %s", mid, match)
            continue
        matches.append(match)
    return matches


async def _recent_matches(riot: RiotAPI, puuid: str, queue: int) -> list[Match]:
    ids = await riot.get_match_ids(puuid, count=CHAMPION_MATCH_COUNT, queue=queue)
    return await _fetch_matches(riot, ids)


async def _recent_normal_sr_matches(riot: RiotAPI, puuid: str) -> list[Match]:
    """Les CHAMPION_MATCH_COUNT dernières normales de la Faille (ni ARAM, ni Flex).

    Une liste d'IDs par file (Riot filtre lui-même), puis les plus récentes toutes files confondues :
    au plus 4 listes + 20 détails, sans jamais télécharger d'ARAM.
    """
    ids_by_queue = await asyncio.gather(
        *(riot.get_match_ids(puuid, count=CHAMPION_MATCH_COUNT, queue=q) for q in sorted(NORMAL_SR_QUEUES))
    )
    ids = sorted({mid for ids in ids_by_queue for mid in ids}, key=match_sort_key, reverse=True)
    return await _fetch_matches(riot, ids[:CHAMPION_MATCH_COUNT])


async def load_champion_comparison(
    riot: RiotAPI,
    lolalytics: Lolalytics,
    platform: str,
    player: PlayerRef,
    champion: Champion,
    lang: str = DEFAULT_LANGUAGE,
    queue: str = CHAMPION_QUEUE_RANKED,
) -> discord.Embed:
    """Parties du joueur sur ce champion (parmi ses dernières de la file choisie) face à lolalytics.

    `queue` : « ranked » (classées Solo/Duo) ou « normal » (normales de la Faille).
    """
    if queue == CHAMPION_QUEUE_NORMAL:
        scan = _recent_normal_sr_matches(riot, player.puuid)
    else:
        scan = _recent_matches(riot, player.puuid, queue=QUEUE_RANKED_SOLO)
    entries, matches = await asyncio.gather(
        riot.league_entries(platform, player.puuid, COMMAND_CACHE_S), scan
    )
    parts = []
    for match in matches:
        part = match.participant(player.puuid)
        if part and part.champion.lower() == champion.key.lower() and not match.is_remake(part):
            parts.append(part)
    if not parts:
        raise UserFacingError(
            "champion_no_games",
            champion=champion.name,
            player=player.display,
            count=CHAMPION_MATCH_COUNT,
            queue=t(lang, f"champ_queue_{queue}"),
        )

    solo = find_solo_queue(entries)
    tier = solo.get("tier") if solo else None
    position = main_position(parts)
    try:
        reference = await lolalytics.averages(champion.key, tier, position)
    except LolalyticsError as exc:
        logger.error("lolalytics indisponible : %s", exc)
        raise UserFacingError("lolalytics_unavailable") from exc
    return build_champion_embed(
        player,
        champion.name,
        PlayerAverages.of(parts),
        reference,
        tier=tier,
        position=position,
        scanned=len(matches),
        queue=queue,
        lang=lang,
    )
