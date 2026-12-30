"""Alertes d'exemple de /test_alert : joueur et parties fictifs, rendus par le vrai code, sans l'API Riot."""

from __future__ import annotations

import time

import discord

from database import TrackedPlayer
from i18n import DEFAULT_LANGUAGE, VariantPicker
from models import QUEUE_RANKED_SOLO, Match, Participant, PlayerRef
from ranks import LpChange, Rank
from sessions import Session, SessionGame

from .match import alert_text, build_match_embed
from .session import build_session_card
from .views import MatchDetailsButton

EXAMPLE_PLAYER = PlayerRef("BotDiff", "DEMO", "example")
EXAMPLE_ICON_ID = 29  # icône de profil donnée à tous les nouveaux comptes
# Même format qu'un vrai identifiant : le bouton Détails le reconnaît, même après un redémarrage.
EXAMPLE_MATCH_ID = "EXAMPLE_1"


def _participant(
    champion: str,
    position: str,
    team: int,
    score: tuple[int, int, int],
    damage: int,
    cs: int,
    vision: int,
    items: tuple[int, ...] = (),
    puuid: str = "",
) -> Participant:
    kills, deaths, assists = score
    return Participant(
        puuid=puuid or f"example-{champion}",
        name=champion,
        champion=champion,
        team_id=team,
        win=team == 100,
        kills=kills,
        deaths=deaths,
        assists=assists,
        cs=cs,
        damage=damage,
        vision=vision,
        items=items,
        spells=(4, 14),
        early_surrender=False,
        gold=4500 + 20 * cs + 300 * kills + 100 * assists,
        position=position,
    )


EXAMPLE_MATCH = Match(
    match_id=EXAMPLE_MATCH_ID,
    queue_id=QUEUE_RANKED_SOLO,
    duration=1912,
    objectives={100: {"riftHerald": 1, "dragon": 3, "baron": 1}, 200: {"dragon": 1}},
    participants=(
        _participant("Darius", "TOP", 100, (5, 4, 4), 19800, 198, 17),
        _participant("LeeSin", "JUNGLE", 100, (6, 3, 12), 17400, 171, 32),
        _participant(
            "Ahri",
            "MIDDLE",
            100,
            (11, 2, 9),
            31200,
            224,
            24,
            items=(6655, 3020, 3089, 3157, 3135, 3340),
            puuid=EXAMPLE_PLAYER.puuid,
        ),
        _participant("Jinx", "BOTTOM", 100, (8, 3, 7), 26100, 231, 15),
        _participant("Thresh", "UTILITY", 100, (1, 4, 19), 6900, 31, 71),
        _participant("Garen", "TOP", 200, (3, 6, 2), 15300, 187, 14),
        _participant("Zed", "JUNGLE", 200, (6, 7, 3), 18900, 162, 21),
        _participant("Lux", "MIDDLE", 200, (3, 6, 6), 17700, 176, 26),
        _participant("Kaisa", "BOTTOM", 200, (4, 5, 4), 21500, 209, 16),
        _participant("Nautilus", "UTILITY", 200, (0, 7, 10), 5200, 28, 58),
    ),
)

# Session d'exemple : (victoire, champion, LP), dans l'ordre. Deux victoires, puis la partie de trop…
_EXAMPLE_SESSION = (
    (True, "Yasuo", 21),
    (True, "Yasuo", 20),
    (False, "Yasuo", -19),
    (False, "Yone", -20),
    (False, "Yasuo", -21),
)


def example_session(now: float | None = None) -> Session:
    end = int(now or time.time())
    last = len(_EXAMPLE_SESSION) - 1
    return Session(
        tuple(
            SessionGame(
                match_id=f"EXAMPLE_{i + 1}",
                win=win,
                ended_at=end - (last - i) * 2400,
                duration=1900 + 60 * i,
                champion=champion,
                lp_delta=lp,
                queue_id=QUEUE_RANKED_SOLO,
            )
            for i, (win, champion, lp) in enumerate(_EXAMPLE_SESSION)
        )
    )


async def build_example_alert(
    guild_id: int, picker: VariantPicker, lang: str = DEFAULT_LANGUAGE, signed: bool = False
) -> tuple[str, list[discord.Embed], list[discord.File], discord.ui.View]:
    """Phrase, carte, image et bouton d'une alerte de fin de partie fictive."""
    puuid = EXAMPLE_PLAYER.puuid
    embeds, files, _ = await build_match_embed(
        EXAMPLE_MATCH,
        [EXAMPLE_PLAYER],
        streaks={puuid: 4},
        lp={puuid: LpChange(Rank("GOLD", "II", 33), Rank("GOLD", "II", 54))},
        lang=lang,
    )
    intro = alert_text(EXAMPLE_MATCH, [EXAMPLE_PLAYER], picker, guild_id, lang, signed)
    # Ni Profil ni DPM.LOL : ce joueur n'existe pas. Détails marche (voir MatchDetailsButton.callback).
    view = discord.ui.View(timeout=None)
    view.add_item(MatchDetailsButton(EXAMPLE_MATCH_ID, lang))
    return intro, embeds, files, view


async def build_example_session(
    guild_id: int, picker: VariantPicker, lang: str = DEFAULT_LANGUAGE, signed: bool = False
) -> tuple[discord.Embed, list[discord.File]]:
    player = EXAMPLE_PLAYER
    tracked = TrackedPlayer(
        player.riot_id, player.tag, player.puuid, guild_id, None, solo_tier="GOLD", solo_rank="II", solo_lp=54
    )
    return await build_session_card(tracked, example_session(), lang, picker, signed)
