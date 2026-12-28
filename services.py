"""Opérations partagées entre les commandes slash et les boutons."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import discord

from database import Database
from embeds.champion import PlayerAverages, build_champion_embed, main_position
from embeds.compare import Form, build_compare_embed
from embeds.history import build_history_embed
from embeds.profile import build_profile_embed
from embeds.utils import Champion
from i18n import DEFAULT_LANGUAGE, t
from leaderboard import counts_for_leaderboard
from lolalytics import Lolalytics, LolalyticsError
from lp_history import LpHistory, with_current
from models import QUEUE_RANKED_SOLO, Match, PlayerRef
from ranks import find_solo_queue, ranks_from_entries
from riot_api import RiotAPI, RiotAPIError

logger = logging.getLogger("botdiff.services")

PROFILE_MATCH_COUNT = 10
# Âge maximal des données Riot réutilisées par les commandes (la boucle de suivi les rafraîchit toutes les 2 min)
COMMAND_CACHE_S = 150
HISTORY_MATCH_COUNT = 5
CHAMPION_MATCH_COUNT = 20  # classées Solo/Duo parcourues par /champion
COMPARE_MATCH_COUNT = 20  # dernières parties parcourues pour chaque joueur par /compare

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


async def player_from_puuid(riot: RiotAPI, puuid: str) -> PlayerRef:
    """Riot ID actuel d'un PUUID (suit les changements de pseudo)."""
    account = await riot.get_account_by_puuid(puuid)
    return PlayerRef(account.get("gameName", "?"), account.get("tagLine", "?"), puuid)


def _lp_history(
    db: Database, player: PlayerRef, guild_id: int | None, entries: list[dict[str, Any]]
) -> LpHistory | None:
    """Courbe Solo/Duo. None si le joueur n'est pas suivi sur ce serveur ou sans historique."""
    if guild_id is None or all(p.puuid != player.puuid for p in db.list_players(guild_id)):
        return None
    now = int(time.time())
    rank = ranks_from_entries(entries).get(QUEUE_RANKED_SOLO)
    points = with_current(db.lp_history(player.puuid, QUEUE_RANKED_SOLO), rank and rank.total_lp, now)
    return LpHistory(points, now) if len(points) >= 2 else None


async def load_profile(
    riot: RiotAPI, db: Database, player: PlayerRef, guild_id: int | None, lang: str = DEFAULT_LANGUAGE
) -> Message:
    summoner, league_entries, matches = await asyncio.gather(
        riot.summoner(player.puuid, COMMAND_CACHE_S),
        riot.league_entries(player.puuid, COMMAND_CACHE_S),
        riot.get_recent_matches(player.puuid, PROFILE_MATCH_COUNT, COMMAND_CACHE_S),
    )
    history = _lp_history(db, player, guild_id, league_entries)
    embed, files, view = await build_profile_embed(
        player, summoner, league_entries, matches, lang, lp=history
    )
    return [embed], files, view


async def load_history(riot: RiotAPI, player: PlayerRef, lang: str = DEFAULT_LANGUAGE) -> Message:
    matches = await riot.get_recent_matches(player.puuid, HISTORY_MATCH_COUNT, COMMAND_CACHE_S)
    if not matches:
        raise UserFacingError("no_recent_games", player=player.display)
    return await build_history_embed(player, matches, lang)


async def load_champion_comparison(
    riot: RiotAPI,
    lolalytics: Lolalytics,
    player: PlayerRef,
    champion: Champion,
    lang: str = DEFAULT_LANGUAGE,
    *,
    tier: str | None = None,
) -> discord.Embed:
    """Parties du joueur sur ce champion (parmi ses dernières classées Solo/Duo) face à lolalytics.

    `tier` : rang auquel se comparer ; par défaut, le rang Solo/Duo du joueur (tous rangs s'il n'est pas classé).
    """

    async def compared_tier() -> str | None:
        if tier:
            return tier
        solo = find_solo_queue(await riot.league_entries(player.puuid, COMMAND_CACHE_S))
        return solo.get("tier") if solo else None

    reference_tier, match_ids = await asyncio.gather(
        compared_tier(),
        riot.get_match_ids(player.puuid, count=CHAMPION_MATCH_COUNT, queue=QUEUE_RANKED_SOLO),
    )
    results = await asyncio.gather(*(riot.get_match(mid) for mid in match_ids), return_exceptions=True)
    parts = []
    for mid, match in zip(match_ids, results, strict=True):
        if isinstance(match, BaseException):
            logger.warning("Impossible de récupérer le match %s : %s", mid, match)
            continue
        part = match.participant(player.puuid)
        if part and part.champion.lower() == champion.key.lower() and not match.is_remake(part):
            parts.append(part)
    if not parts:
        raise UserFacingError(
            "champion_no_games", champion=champion.name, player=player.display, count=CHAMPION_MATCH_COUNT
        )

    position = main_position(parts)
    try:
        reference = await lolalytics.averages(champion.key, reference_tier, position)
    except LolalyticsError as exc:
        logger.error("lolalytics indisponible : %s", exc)
        raise UserFacingError("lolalytics_unavailable") from exc
    return build_champion_embed(
        player,
        champion.name,
        PlayerAverages.of(parts),
        reference,
        tier=reference_tier,
        position=position,
        scanned=len(match_ids),
        lang=lang,
    )


async def load_comparison(
    riot: RiotAPI, left: PlayerRef, right: PlayerRef, lang: str = DEFAULT_LANGUAGE
) -> tuple[list[discord.Embed], discord.File]:
    """Deux joueurs face à face : rang Solo/Duo et moyennes sur leurs dernières classées et normales."""
    if left.puuid == right.puuid:
        raise UserFacingError("compare_same_player", player=left.display)

    async def load(player: PlayerRef) -> tuple[Form, list[Match]]:
        entries, matches = await asyncio.gather(
            riot.league_entries(player.puuid, COMMAND_CACHE_S),
            riot.get_recent_matches(player.puuid, COMPARE_MATCH_COUNT, COMMAND_CACHE_S),
        )
        # Comme le classement : l'ARAM et l'Arène fausseraient les CS et les dégâts.
        kept = [
            m
            for m in matches
            if counts_for_leaderboard(m)
            and (part := m.participant(player.puuid)) is not None
            and not m.is_remake(part)
        ]
        if not kept:
            raise UserFacingError("compare_no_games", player=player.display, count=COMPARE_MATCH_COUNT)
        return Form.of(player, ranks_from_entries(entries).get(QUEUE_RANKED_SOLO), kept), kept

    (a, a_matches), (b, b_matches) = await asyncio.gather(load(left), load(right))
    return await build_compare_embed(a, b, a_matches + b_matches, lang)
