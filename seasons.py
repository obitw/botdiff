"""Nouvelle saison classée : reconnaître la remise à zéro des rangs, et garder le rang final de la saison."""

from __future__ import annotations

from datetime import datetime, timedelta

from leaderboard import TIMEZONE
from ranks import APEX_TIERS, DIVISION_ORDER, TIER_ORDER, Rank

# Saison dont le rang final est gardé. Il est encore relevé quelques heures après la fin : la saison finit plus
# tard en Amérique, et un rang déjà remis à zéro n'écrase jamais le rang final (voir is_newer_season).
SEASON = "2026"
SEASON_END = datetime(2027, 1, 7, tzinfo=TIMEZONE)
SEASON_SAVE_UNTIL = SEASON_END + timedelta(hours=12)
# Au-delà, le rang d'avant un reset est celui d'une autre saison.
SEASON_FORGOTTEN = SEASON_END + timedelta(days=90)

# Le decay ne touche que les rangs Diamant et plus, et s'arrête en Émeraude.
DECAY_FROM = TIER_ORDER["DIAMOND"] * 4
DECAY_TO = TIER_ORDER["EMERALD"] * 4


def _divisions(rank: Rank) -> int:
    """Nombre de divisions depuis Iron IV. Master et au-dessus n'en font qu'une."""
    tier = rank.tier.upper()
    if tier in APEX_TIERS:
        return TIER_ORDER["MASTER"] * 4
    return TIER_ORDER.get(tier, 0) * 4 + DIVISION_ORDER.get(rank.division, 0)


def season_reset(old: Rank | None, new: Rank, games: int = 1) -> bool:
    """Le rang a-t-il été remis à zéro entre les deux ? `games` : classées jouées entre-temps.

    Une défaite fait perdre une division au plus. Le nombre de parties de la saison repère aussi les resets
    qui ne se voient pas au rang (Iron III → Iron IV).
    """
    if old is None:
        return False
    if new.season_games is not None and new.season_games <= games:
        return True  # toutes les parties de la saison sont là : l'ancien rang date d'avant
    if _divisions(old) >= DECAY_FROM and _divisions(new) >= DECAY_TO:
        return False  # longue pause en Diamant ou plus : un reset ramène bien plus bas
    return _divisions(old) - _divisions(new) > games


def is_newer_season(saved: Rank, new: Rank) -> bool:
    """`new` vient-il d'une saison plus récente que le rang final enregistré ?"""
    if saved.season_games is None or new.season_games is None:
        return season_reset(saved, new)
    played = new.season_games - saved.season_games
    # Sans partie jouée, un rang qui baisse est du decay : la saison continue.
    return played < 0 or (played > 0 and season_reset(saved, new, played))
