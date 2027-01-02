"""Captures des messages du bot pour la doc (docs/images/).

Les messages sont construits par le vrai code de rendu du bot, avec des joueurs et
des parties fictifs, puis affichés dans une page au style de Discord et capturés
avec Firefox (headless). Les icônes viennent de Data Dragon (accès réseau requis).

    python -m tools.apercus            # depuis la racine du dépôt : régénère docs/images/*.png
    python -m tools.apercus rang tilt  # seulement ces captures (« home » : cartes de la page d'accueil)

Chaque capture existe en anglais (docs/images/x.png, pages anglaises de la doc et README)
et en français (docs/images/x.fr.png, pages françaises : choisie par mkdocs-static-i18n).
Les alertes animées sont en x.webp : l'animation joue dans le message.
À relancer quand l'affichage d'un message change.
"""

from __future__ import annotations

import asyncio
import html
import io
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import discord
from PIL import Image, ImageChops, ImageDraw, ImageSequence

from daily_lp import DayLp
from database import PlayedGame, PlayerResults, TrackedPlayer
from embeds import utils as eutils
from embeds.alerts import build_goal_reached_card, build_rank_change_card
from embeds.champion import PlayerAverages, build_champion_card
from embeds.compare import Form, build_compare_embed
from embeds.daily_lp import build_daily_lp_card
from embeds.goals import build_goals_card
from embeds.history import build_history_embed
from embeds.leaderboard import build_week_cards
from embeds.live import build_live_card
from embeds.match import alert_text, build_match_embed, build_team_details_card
from embeds.players import build_list_embed
from embeds.profile import build_profile_embed
from embeds.recap import build_recap_cards
from embeds.session import build_session_card
from embeds.views import ClaimView
from goals import Goal, evaluate
from i18n import VariantPicker, t, variant
from leaderboard import TIMEZONE, Week
from lolalytics import ChampionAverages
from lp_history import LpHistory, LpPoint
from models import LiveGame, Match, PlayerRef
from ranks import LpChange, Rank, RankChange, short_label
from sessions import Session, SessionGame
from webhooks import sender_name
from year_recap import Duo, PlayerYear, Recap, TopChampion

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"
AVATAR = IMAGES / "avatar.png"
OUT = Path(tempfile.mkdtemp(prefix="botdiff-apercus-"))
LANGUAGES = ("en", "fr")
LANG = "en"  # langue en cours de génération (voir generate)
# Ce que Discord affiche autour des messages, dans chaque langue.
CHROME = {
    "en": {"today": "Today at {time}", "channel": "#alerts", "member": "member"},
    "fr": {"today": "Aujourd'hui à {time}", "channel": "#alertes", "member": "membre"},
}

K = PlayerRef("Kaelis", "EUW", "p-kaelis", 12345)
M = PlayerRef("Mira", "EUW", "p-mira", 23456)
T = PlayerRef("Tobi", "EUW", "p-tobi", 34567)
Z = PlayerRef("Zephyr", "EUW", "p-zephyr")
N = PlayerRef("Nyx", "EUW", "p-nyx")


# Cartes reprises seules (sans le cadre Discord) sur la page d'accueil du site : docs/images/home-*.webp.
HOME_CARDS = {
    "alerte", "details", "profile", "champion", "compare", "history",
    "goals", "session", "daily_lp", "leaderboard", "tilt", "penta", "goal_reached", "podium",
}  # fmt: skip

FILMS: dict[tuple[str, str], Path] = {}  # (langue, capture) → son animation, jouée dans la capture
FILM_COLOR = (255, 0, 255)  # sa place dans la page capturée
CARD_RADIUS = 8  # voir CSS
FILM_HOLD = 3000  # ms sur la carte finale, avant que l'animation recommence
HOME_FILM_WIDTH = 800  # animations de la page d'accueil : assez net, et 1 Mo environ
ONLY: set[str] = set()  # captures demandées ; vide : toutes

PROFILE_ICONS = {K.puuid: 5367, T.puuid: 4568}  # joueurs au nom de qui une alerte est envoyée


class OnlyFirst(VariantPicker):
    """Toujours la première formulation : des captures identiques d'une génération à l'autre."""

    def index(self, scope, lang, key):
        return 0


ITEMS = {
    "Ahri": [6655, 3020, 3089, 3157, 3135, 0, 3340],
    "Jinx": [6672, 3006, 3031, 3094, 3036, 0, 3363],
    "LeeSin": [6692, 3047, 3071, 3053, 0, 0, 3364],
    "Thresh": [3190, 3117, 3109, 0, 0, 0, 3364],
    "Darius": [6631, 3047, 3053, 3065, 0, 0, 3340],
    "Zed": [6692, 3158, 3142, 6694, 0, 0, 3364],
    "Lux": [6655, 3020, 3089, 0, 0, 0, 3363],
    "Garen": [3078, 3047, 3053, 0, 0, 0, 3340],
    "Kaisa": [3124, 3006, 3115, 3089, 0, 0, 3363],
    "Nautilus": [3190, 3111, 3109, 0, 0, 0, 3364],
    "Yasuo": [6673, 3006, 3031, 0, 0, 0, 3340],
}
SPELLS = {"Jinx": (7, 4), "Thresh": (14, 4), "Nautilus": (14, 4), "LeeSin": (11, 4), "Zed": (14, 4)}

POSITIONS = {
    "Darius": "TOP",
    "Garen": "TOP",
    "LeeSin": "JUNGLE",
    "Zed": "JUNGLE",
    "Ahri": "MIDDLE",
    "Lux": "MIDDLE",
    "Yasuo": "MIDDLE",
    "Jinx": "BOTTOM",
    "Kaisa": "BOTTOM",
    "Thresh": "UTILITY",
    "Nautilus": "UTILITY",
}


def participant(puuid, name, team, win, champ, k, d, a, dmg, cs, vision):
    p = {
        "puuid": puuid,
        "riotIdGameName": name,
        "teamId": team,
        "win": win,
        "championName": champ,
        "teamPosition": POSITIONS[champ],
        "kills": k,
        "deaths": d,
        "assists": a,
        "totalDamageDealtToChampions": dmg,
        "goldEarned": 4500 + 20 * cs + 300 * k + 100 * a,
        "totalMinionsKilled": cs,
        "neutralMinionsKilled": 0,
        "visionScore": vision,
        "summoner1Id": SPELLS.get(champ, (4, 12))[0],
        "summoner2Id": SPELLS.get(champ, (4, 12))[1],
    }
    for i, item in enumerate(ITEMS[champ]):
        if item:
            p[f"item{i}"] = item
    return p


def with_multi_kills(parts, **multi):
    """`multi` : PUUID → meilleur multikill."""
    return [{**p, "largestMultiKill": multi.get(p["puuid"], 1)} for p in parts]


def match(match_id, parts, duration=1912, queue=420):
    return Match.from_api(
        {
            "metadata": {"matchId": match_id},
            "info": {
                "gameDuration": duration,
                "queueId": queue,
                "participants": parts,
                "gameEndTimestamp": int(time.time() * 1000),
            },
        }
    )


MAIN = match(
    "EUW1_7000000001",
    with_multi_kills(
        [
            participant(K.puuid, "Kaelis", 100, True, "Ahri", 11, 3, 9, 31840, 214, 22),
            participant(M.puuid, "Mira", 100, True, "Jinx", 9, 4, 12, 28710, 248, 14),
            participant("a", "Rokk", 100, True, "LeeSin", 6, 5, 14, 17320, 41, 31),
            participant("b", "Pebble", 100, True, "Thresh", 1, 6, 21, 6240, 28, 78),
            participant("c", "Vargo", 100, True, "Darius", 5, 4, 3, 19870, 186, 12),
            participant("d", "Shade", 200, False, "Zed", 8, 7, 4, 24510, 192, 15),
            participant("e", "Lumen", 200, False, "Lux", 3, 8, 9, 18930, 176, 19),
            participant("f", "Bastion", 200, False, "Garen", 4, 6, 2, 15210, 171, 9),
            participant("g", "Viol", 200, False, "Kaisa", 5, 7, 6, 21780, 231, 11),
            participant("h", "Anchor", 200, False, "Nautilus", 0, 6, 10, 5120, 31, 64),
        ],
        **{K.puuid: 3, M.puuid: 2, "e": 2},
    ),
)


FILLERS = ("LeeSin", "Thresh", "Darius", "Jinx", "Garen", "Kaisa", "Nautilus", "Zed", "Lux")


def history_matches():
    rows = [
        ("Ahri", True, 11, 3, 9, 214, 1912, 420),
        ("Ahri", True, 7, 2, 11, 198, 1764, 420),
        ("Lux", False, 2, 6, 8, 165, 2041, 420),
        ("Ahri", True, 9, 4, 6, 221, 1830, 440),
        ("Zed", False, 4, 7, 3, 187, 1695, 420),
    ]
    out = []
    for i, (champ, win, k, d, a, cs, dur, queue) in enumerate(rows):
        out.append(
            match(
                f"EUW1_70000000{i}",
                [
                    participant(K.puuid, "Kaelis", 100, win, champ, k, d, a, 20000, cs, 20),
                    *(
                        participant(
                            f"{i}{n}", "", 100 if n < 4 else 200, win == (n < 4), c, 5, 5, 7, 17000, 150, 20
                        )
                        for n, c in enumerate(FILLERS)
                    ),
                ],
                duration=dur,
                queue=queue,
            )
        )
    return out


def week_games() -> list[PlayedGame]:
    """Quelques parties de la semaine, pour les awards."""
    rows = [
        # (joueur, partie, victoire, K, D, A, vision, champion, LP)
        (K, 1, True, 11, 3, 9, 22, "Ahri", 21), (M, 1, True, 9, 4, 12, 14, "Jinx", 20),
        (K, 2, True, 7, 2, 11, 24, "Ahri", 22), (M, 2, True, 6, 5, 8, 12, "Jinx", 19),
        (K, 3, True, 9, 4, 6, 19, "Ahri", 20), (M, 3, False, 4, 7, 5, 13, "Kaisa", -18),
        (T, 4, False, 1, 11, 3, 6, "Yasuo", -20), (Z, 4, False, 3, 6, 9, 41, "Thresh", -17),
        (T, 5, False, 2, 9, 4, 7, "Yasuo", -21), (Z, 5, False, 1, 5, 12, 47, "Thresh", -16),
        (T, 6, False, 4, 10, 2, 5, "Yasuo", -19),
    ]  # fmt: skip
    return [
        PlayedGame(p.riot_id, p.tag, p.puuid, f"W{game}", win, k, d, a, vision, champion, 100, lp)
        for p, game, win, k, d, a, vision, champion, lp in rows
    ]


# ── Rendu HTML façon Discord ────────────────────────────────
NAMES = {"12345": "Kaelis", "23456": "Mira", "34567": "Tobi", "42": "Zephyr"}


def md(text: str | None) -> str:
    if not text:
        return ""
    out = []
    for line in text.split("\n"):
        cls = ""
        if line.startswith("### "):
            line, cls = line[4:], "h3"
        elif line.startswith("-# "):
            line, cls = line[3:], "sub"
        s = html.escape(line, quote=False)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"<a>\1</a>", s)
        s = re.sub(
            r"&lt;@!?(\d+)&gt;",
            lambda m: f'<span class="mention">@{NAMES.get(m[1], CHROME[LANG]["member"])}</span>',
            s,
        )
        s = re.sub(r"&lt;#(\d+)&gt;", f'<span class="mention">{CHROME[LANG]["channel"]}</span>', s)
        out.append(f'<div class="{cls}">{s or "&nbsp;"}</div>' if cls else (s or ""))
    joined = ""
    for i, piece in enumerate(out):
        joined += piece
        if i < len(out) - 1 and not piece.startswith("<div"):
            joined += "<br>"
    return joined


def src(url: str | None, files: dict[str, str]) -> str:
    if not url:
        return ""
    if url.startswith("attachment://"):
        return files[url.removeprefix("attachment://")]
    return url


def embed_html(e: discord.Embed, files: dict[str, str]) -> str:
    d = e.to_dict()
    image = d.get("image", {}).get("url", "")
    if image.startswith("attachment://"):  # carte dessinée : l'image sans cadre (embeds/message.py)
        text = f'<div class="content">{md(d["description"])}</div>' if d.get("description") else ""
        footer = f'<div class="sub">{md(d["footer"]["text"])}</div>' if d.get("footer") else ""
        return f'{text}<img class="card" src="{src(image, files)}">{footer}'
    color = f"#{d.get('color', 0x1E1F22):06x}"
    parts = []
    if a := d.get("author"):
        icon = f'<img class="author-icon" src="{src(a.get("icon_url"), files)}">' if a.get("icon_url") else ""
        parts.append(f'<div class="author">{icon}{html.escape(a["name"])}</div>')
    if d.get("title"):
        parts.append(f'<div class="title">{md(d["title"])}</div>')
    if d.get("description"):
        parts.append(f'<div class="desc">{md(d["description"])}</div>')
    if fields := d.get("fields"):
        cells = []
        for f in fields:
            span = "inline" if f.get("inline") else "full"
            cells.append(
                f'<div class="field {span}"><div class="fname">{md(f["name"])}</div><div>{md(f["value"])}</div></div>'
            )
        parts.append(f'<div class="fields">{"".join(cells)}</div>')
    if footer := d.get("footer"):
        text = footer["text"]
        if e.timestamp is not None:
            when = e.timestamp.astimezone(TIMEZONE).strftime("%H:%M")
            text += "  •  " + CHROME[LANG]["today"].format(time=when)
        parts.append(f'<div class="footer">{html.escape(text)}</div>')
    thumb = ""
    if th := d.get("thumbnail"):
        thumb = f'<img class="thumb" src="{src(th["url"], files)}">'
    body = f'<div class="ebody">{"".join(parts)}</div>{thumb}'
    return f'<div class="embed" style="border-left-color:{color}">{body}</div>'


def buttons_html(view: discord.ui.View | None) -> str:
    if view is None:
        return ""
    out = []
    for child in view.children:
        item = getattr(child, "item", child)
        label = html.escape(item.label or "")
        emoji = f"{item.emoji} " if item.emoji else ""
        if item.url:
            out.append(f'<span class="btn link">{emoji}{label} <span class="ext">↗</span></span>')
        else:
            out.append(f'<span class="btn">{emoji}{label}</span>')
    return f'<div class="buttons">{"".join(out)}</div>' if out else ""


CSS = """
body { margin:0; background:#313338; font-family:'Noto Sans','DejaVu Sans',sans-serif; color:#dbdee1; }
.msg { display:flex; padding:16px 16px 18px 16px; width:640px; }
.avatar { width:40px; height:40px; border-radius:50%; margin-right:16px; flex:none; }
.head { font-size:15px; margin-bottom:2px; }
.name { color:#f2f3f5; font-weight:600; }
.app { background:#5865f2; color:#fff; font-size:10px; font-weight:700; padding:1px 4px; border-radius:3px; margin:0 6px; vertical-align:2px; }
.time { color:#949ba4; font-size:12px; }
.content { font-size:15px; line-height:1.4; margin-bottom:4px; }
.embed { display:flex; background:#2b2d31; border-left:4px solid; border-radius:4px; padding:10px 16px 14px 12px;
  max-width:520px; margin-top:6px; font-size:14px; line-height:1.4; }
.ebody { flex:1; min-width:0; }
.thumb { width:80px; height:80px; object-fit:contain; margin-left:16px; border-radius:4px; flex:none; }
.author { display:flex; align-items:center; font-weight:600; font-size:14px; color:#f2f3f5; margin-bottom:6px; }
.author-icon { width:24px; height:24px; border-radius:50%; margin-right:8px; }
.title { font-weight:700; font-size:16px; color:#f2f3f5; margin-bottom:6px; }
.desc { color:#dbdee1; }
.h3 { font-size:17px; font-weight:700; color:#f2f3f5; margin:2px 0 4px; }
.sub { font-size:12px; color:#949ba4; }
code { white-space:pre; background:#1e1f22; border-radius:3px; padding:0 3px; font-family:'DejaVu Sans Mono',monospace; font-size:12.5px; }
b { color:#f2f3f5; }
a { color:#00a8fc; }
.mention { background:rgba(88,101,242,.3); color:#c9cdfb; border-radius:3px; padding:0 2px; font-weight:500; }
.fields { display:flex; flex-wrap:wrap; gap:8px 16px; margin-top:8px; }
.field.inline { flex:1 1 30%; min-width:140px; }
.field.full { flex:1 1 100%; }
.fname { font-weight:700; color:#f2f3f5; margin-bottom:2px; }
.card { display:block; width:550px; margin-top:6px; border-radius:8px; }
.footer { font-size:12px; color:#b5bac1; margin-top:8px; }
.buttons { display:flex; flex-wrap:wrap; gap:8px; margin-top:8px; }
.btn { background:#4e5058; color:#fff; font-size:14px; font-weight:500; padding:5px 14px; border-radius:3px; }
.ext { font-size:11px; opacity:.8; }
"""


def wanted(name: str) -> bool:
    """Une animation prend plusieurs secondes : on ne la dessine que si sa capture est demandée."""
    return not ONLY or name in ONLY or name in HOME_CARDS


async def icon_url(player: PlayerRef) -> str:
    version = await eutils.get_ddragon_version()
    return eutils.DDRAGON_PROFILE_ICON.format(version=version, icon_id=PROFILE_ICONS[player.puuid])


async def page(
    name: str,
    content: str | None,
    embeds: list[discord.Embed],
    files: list[discord.File],
    view=None,
    players: list[PlayerRef] | None = None,
) -> None:
    """`players` : joueurs au nom de qui l'alerte est envoyée (webhooks.py) ; sinon, c'est le bot."""
    out = OUT / LANG
    out.mkdir(exist_ok=True)
    mapping = {}
    if name in HOME_CARDS:
        # Alerte : le premier joueur suffit. Classement : les awards, le podium a son animation.
        file = files[1] if name == "leaderboard" else files[0]
        save_home("awards" if name == "leaderboard" else name, file.fp.read(), LANG)
    for f in files:
        path = out / f"{name}-{f.filename}"
        f.fp.seek(0)
        path.write_bytes(f.fp.read())
        if path.suffix == ".webp":  # animation : mise à sa place après la capture (voir animate)
            FILMS[LANG, name] = path
            size = Image.open(path).size
            path = path.with_suffix(".png")
            Image.new("RGB", size, FILM_COLOR).save(path)
        mapping[f.filename] = path.name
    body = "".join(embed_html(e, mapping) for e in embeds)
    text = f'<div class="content">{md(content)}</div>' if content else ""
    author = html.escape(sender_name(players)) if players else "BotDiff"
    avatar = await icon_url(players[0]) if players else AVATAR.as_uri()
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="msg"><img class="avatar" src="{avatar}"><div>
<div class="head"><span class="name">{author}</span><span class="app">APP</span><span class="time">{CHROME[LANG]["today"].format(time="21:47")}</span></div>
{text}{body}{buttons_html(view)}</div></div></body></html>"""
    (out / f"{name}.html").write_text(doc)


def tracked(ref: PlayerRef, tier=None, div=None, lp=None, discord_id=None) -> TrackedPlayer:
    return TrackedPlayer(ref.riot_id, ref.tag, ref.puuid, 1, None, 0, tier, div, lp, discord_id)


def lp_history(now: int) -> LpHistory:
    """Deux mois de classées fictives, de Bronze I à Gold I (toujours les mêmes)."""
    rng = random.Random(8)
    target, count = Rank("GOLD", "I", 12).total_lp, 130
    totals = [620]
    for i in range(1, count):
        goal_lp = 620 + (target - 620) * min(i / count * 1.6, 1) - (90 if i > 100 else 0)
        win = rng.random() < 0.5 + (goal_lp - totals[-1]) / 400
        totals.append(totals[-1] + (rng.randint(18, 24) if win else -rng.randint(17, 22)))
    totals = [lp + target - totals[-1] for lp in totals]
    points = [LpPoint(now - int((count - 1 - i) * 62 * 86400 / count), lp) for i, lp in enumerate(totals)]
    return LpHistory(points, now)


def save_film(path: Path, frames: list[Image.Image], durations: list[int]) -> None:
    """Le bot s'arrête plus longtemps sur la carte finale ; sur le site, on croirait l'animation terminée."""
    durations = [*durations[:-1], min(durations[-1], FILM_HOLD)]
    frames[0].save(
        path,
        "WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        quality=78,
        method=4,
    )


def save_home(name: str, data: bytes, lang: str = "en", width: int = 1200) -> None:
    """Image de la page d'accueil, allégée : docs/images/home-<name>.webp (ou .fr.webp).
    Une animation a aussi son image fixe (home-<name>-still), pour qui a réduit les animations."""
    image = Image.open(io.BytesIO(data))
    suffix = "" if lang == "en" else f".{lang}"
    if getattr(image, "is_animated", False):
        size = (HOME_FILM_WIDTH, round(image.height * HOME_FILM_WIDTH / image.width))
        frames, durations = [], []
        for picture in ImageSequence.Iterator(image):
            frames.append(picture.convert("RGB").resize(size, Image.Resampling.LANCZOS))
            durations.append(picture.info["duration"])
        save_film(IMAGES / f"home-{name}{suffix}.webp", frames, durations)
        image.seek(0)
        name += "-still"
    image.thumbnail((width, width))
    image.save(IMAGES / f"home-{name}{suffix}.webp", quality=84, method=6)


async def home_art() -> None:
    """Images de l'accueil sans texte : fond, avatars des joueurs et emblèmes de rang."""
    urls = {
        "yasuo": eutils.DDRAGON_CHAMPION_ART.format(champion="Yasuo"),
        "tobi": await icon_url(T),
        "kaelis": await icon_url(K),
    }
    for name, url in urls.items():
        async with eutils.get_session().get(url) as response:
            response.raise_for_status()
            save_home(name, await response.read(), width=1280 if name == "yasuo" else 96)
    for tier in ("gold", "platinum"):
        save_home(tier, (ROOT / "assets" / "rank" / f"{tier}.png").read_bytes(), width=520)


async def tilted_game(lang: str) -> tuple[list[discord.Embed], list[discord.File], discord.ui.View]:
    """La 4e défaite d'affilée de Tobi : son alerte commence par l'animation de tilt."""
    others = [c for c in FILLERS if c != "Lux"] + ["Ahri"]
    game = match(
        "EUW1_1",
        [participant(T.puuid, "Tobi", 100, False, "Yasuo", 1, 11, 3, 9800, 141, 9)]
        + [
            participant(f"x{i}", "", 100 if i < 4 else 200, i >= 4, c, 6, 4, 8, 21000, 150, 20)
            for i, c in enumerate(others)
        ],
        duration=1570,
    )
    lp = {T.puuid: LpChange(Rank("SILVER", "I", 88), Rank("SILVER", "I", 70))}
    return await build_match_embed(game, [T], streaks={T.puuid: -4}, lp=lp, lang=lang)


async def home_cards(lang: str) -> None:
    """Carte de la page d'accueil du site : la game de Tobi, au début (la fin vient de l'alerte tilt)."""
    start = LiveGame.from_api(
        {
            "gameId": 1,
            "gameQueueConfigId": 420,
            "gameType": "MATCHED_GAME",
            "gameMode": "CLASSIC",
            "participants": [{"puuid": T.puuid, "championId": 157, "teamId": 100}],
        }
    )
    tobi = tracked(T, "SILVER", "I", 88)
    tobi.streak = -3
    _, (live,) = await build_live_card(start, [tobi], lang)
    save_home("live", live.fp.read(), lang)


async def generate(lang: str) -> None:
    global LANG
    LANG = lang
    # 1. Alerte de fin de partie (premade de deux joueurs suivis).
    lp = {
        K.puuid: LpChange(Rank("GOLD", "II", 71), Rank("GOLD", "I", 12)),
        M.puuid: LpChange(Rank("GOLD", "IV", 40), Rank("GOLD", "IV", 62)),
    }
    embeds, files, view = await build_match_embed(
        MAIN, [K, M], streaks={K.puuid: 4, M.puuid: 2}, lp=lp, lang=LANG
    )
    await page(
        "alerte",
        alert_text(MAIN, [K, M], OnlyFirst(), 1, LANG, signed=True),
        embeds,
        files,
        view,
        [K, M],
    )

    # 2. Bouton Détails.
    details, files = await build_team_details_card(MAIN, {K.puuid: "Kaelis", M.puuid: "Mira"}, LANG)
    await page("details", None, [details], files)

    # 3. Profil.
    entries = [
        {
            "queueType": "RANKED_SOLO_5x5",
            "tier": "GOLD",
            "rank": "I",
            "leaguePoints": 12,
            "wins": 48,
            "losses": 39,
        },
        {
            "queueType": "RANKED_FLEX_SR",
            "tier": "SILVER",
            "rank": "II",
            "leaguePoints": 55,
            "wins": 12,
            "losses": 10,
        },
    ]
    hist = history_matches()
    extra = [
        match(f"EUW1_71{i}", [participant(K.puuid, "Kaelis", 100, i % 3 != 0, c, 8, 4, 7, 23000, 190, 18)])
        for i, c in enumerate(["Ahri", "Ahri", "Lux", "Ahri", "Zed"])
    ]
    embed, files, view = await build_profile_embed(
        K,
        {"summonerLevel": 287, "profileIconId": 5367},
        entries,
        hist + extra,
        LANG,
        lp=lp_history(int(time.time())),
    )
    await page("profile", None, [embed], files, view)

    # 4. Historique.
    embeds, files, view = await build_history_embed(K, hist, LANG)
    await page("history", None, embeds, files, view)

    # 5. Classement de la semaine.
    results = [
        PlayerResults("Kaelis", "EUW", K.puuid, 23, 15),
        PlayerResults("Mira", "EUW", M.puuid, 19, 11),
        PlayerResults("Tobi", "EUW", T.puuid, 14, 5),
        PlayerResults("Zephyr", "EUW", Z.puuid, 9, 6),
        PlayerResults("Nyx", "EUW", N.puuid, 4, 1),
    ]
    week = Week.containing(datetime.now(TIMEZONE))
    embeds, files = await build_week_cards(results, week_games(), week, t(LANG, "leaderboard_current"), LANG)
    await page("leaderboard", None, embeds, files)

    # 6. Objectifs de rang.
    now = datetime.now(TIMEZONE)
    created = int((now - timedelta(days=12)).timestamp())
    played = int((now - timedelta(hours=5)).timestamp())

    def goal(ref, tier, div, start, last, days):
        deadline = (now + timedelta(days=days)).date() if days else None
        return Goal(ref.puuid, 1, tier, div, start, last, deadline, created, played)

    gold_iv = 3 * 400
    goal_entries = [
        (
            tracked(K, "GOLD", "I", 12, 12345),
            goal(K, "PLATINUM", "IV", gold_iv + 150, gold_iv + 290, 26),
            Rank("GOLD", "I", 12),
        ),
        (
            tracked(M, "GOLD", "IV", 62, 23456),
            goal(M, "GOLD", "I", gold_iv + 10, gold_iv + 50, None),
            Rank("GOLD", "IV", 62),
        ),
        (
            tracked(T, "SILVER", "I", 88, 34567),
            goal(T, "GOLD", "IV", 2 * 400 + 250, 2 * 400 + 360, 9),
            Rank("SILVER", "I", 88),
        ),
    ]
    entries = [(p, evaluate(g, r, now)) for p, g, r in goal_entries]
    embed, files = await build_goals_card(entries, t(LANG, "goals_title"), LANG, comment=False)
    await page("goals", None, [embed], files)

    # 7. Changement de tier, avec bannière.
    if wanted("rang"):
        change = RankChange(K, Rank("GOLD", "I", 95), Rank("PLATINUM", "IV", 14))
        text = change.message(LANG, signed=True)
        cards, files = await build_rank_change_card(
            text, change.old, change.new, change.promoted, LANG, "Ahri"
        )
        await page("rang", None, cards, files, players=[K])

    # 8. Alerte tilt, pentakill, objectif atteint et podium du lundi.
    if wanted("tilt"):
        text = variant(LANG, "tilt", 0, player=T.label(signed=True), count=4)
        embeds, films, view = await tilted_game(LANG)
        await page("tilt", text, embeds, films, view, [T])
    if wanted("penta"):
        game = replace(
            MAIN,
            participants=tuple(
                replace(p, largest_multi_kill=5) if p.puuid == K.puuid else p for p in MAIN.participants
            ),
        )
        embeds, films, view = await build_match_embed(
            game, [K], streaks={K.puuid: 4}, lp={K.puuid: lp[K.puuid]}, lang=LANG
        )
        await page(
            "penta", alert_text(game, [K], OnlyFirst(), 1, LANG, signed=True), embeds, films, view, [K]
        )
    if wanted("goal_reached"):
        target = Rank("PLATINUM", "IV")
        text = variant(
            LANG,
            "goal_reached_alert",
            0,
            who="",
            player=K.label(signed=True),
            target=short_label(target, LANG),
        )
        cards, films = await build_goal_reached_card(text.replace("  ", " "), target, LANG, "Ahri")
        await page("goal_reached", None, cards, films, players=[K])
    if wanted("podium"):
        last_week = Week.containing(datetime.now(TIMEZONE), weeks_ago=1)
        embeds, films = await build_week_cards(
            results, week_games(), last_week, t(LANG, "leaderboard_last"), LANG, animated=True
        )
        await page("podium", None, embeds[:1], films[:1])

    # 9. Récap de session : 2 victoires, puis 4 défaites.
    end = int(now.timestamp())
    session = Session(
        tuple(
            SessionGame(f"EUW1_{i}", win, end - (5 - i) * 2400, 1900 + 60 * i, champ, lp_delta=lp)
            for i, (win, champ, lp) in enumerate(
                [
                    (True, "Yasuo", 21),
                    (True, "Yasuo", 20),
                    (False, "Yasuo", -19),
                    (False, "Yone", -20),
                    (False, "Yasuo", -21),
                    (False, "Yasuo", -22),
                ]
            )
        )
    )
    embed, files = await build_session_card(
        tracked(T, "SILVER", "I", 88, 34567), session, LANG, OnlyFirst(), signed=True
    )
    await page("session", None, [embed], files, players=[T])

    # 10. /add et /list.
    await page("add", t(LANG, "added", player=K.display), [], [], ClaimView(K.puuid, LANG))
    players = [
        tracked(K, discord_id=12345),
        tracked(M, discord_id=23456),
        tracked(T, discord_id=34567),
        tracked(Z),
        tracked(N),
    ]
    await page("list", None, [build_list_embed(players, LANG)], [])

    # 11. Alerte en game : deux joueurs suivis dans la même partie.
    # Début à 21:44, juste avant l'heure affichée du message (21:47).
    started = int(now.replace(hour=21, minute=44, second=0, microsecond=0).timestamp()) * 1000
    live = LiveGame.from_api(
        {
            "gameId": 7000000002,
            "gameQueueConfigId": 420,
            "gameType": "MATCHED_GAME",
            "gameMode": "CLASSIC",
            "gameStartTime": started,
            "participants": [
                {"puuid": K.puuid, "championId": 103, "teamId": 100},  # Ahri
                {"puuid": M.puuid, "championId": 222, "teamId": 100},  # Jinx
            ],
        }
    )
    live_players = [tracked(K, "GOLD", "I", 12), tracked(M, "GOLD", "IV", 62)]
    live_players[0].streak = 4
    embed, files = await build_live_card(live, live_players, LANG)
    await page(
        "live",
        variant(LANG, "game_started_many", 0, names=f"{K.cited(signed=True)}, {M.cited(signed=True)}"),
        [embed],
        files,
        players=[K, M],
    )

    # 12. /champion : Ahri, comparé aux joueurs Gold en mid.
    mine = PlayerAverages(games=7, kills=8.1, deaths=5.3, assists=7.0, cs=188.6, damage=28940, gold=12480)
    reference = ChampionAverages(
        kills=7.3, deaths=6.2, assists=7.5, cs=196.3, damage=26420, gold=12240, games=346536
    )
    embed, files = await build_champion_card(
        K, eutils.Champion("Ahri", "Ahri"), mine, reference, tier="GOLD", position="MIDDLE", lang=LANG
    )
    await page("champion", None, [embed], files)

    # 13. /compare.
    left = Form(K, Rank("GOLD", "I", 12), 18, 61.1, 3.42, 6.9, 28940, 21, 6.8, "Ahri", 7)
    right = Form(M, Rank("GOLD", "IV", 62), 16, 56.3, 2.87, 7.6, 25310, 17, 6.1, "Jinx", 9)
    embed, files = await build_compare_embed(left, right, [], LANG)
    await page("compare", None, [embed], files)

    # 14. Bilan LP du jour.
    days = [DayLp(K, 41, 3, 1), DayLp(Z, 18, 2, 1), DayLp(M, -4, 1, 1), DayLp(T, -61, 0, 3)]
    embed, files = await build_daily_lp_card(days, now.date(), 1, OnlyFirst(), LANG)
    await page("daily_lp", None, [embed], files)

    # 15. Récap de l'année.
    players = [
        PlayerYear(K, Rank("PLATINUM", "IV", 14), Rank("GOLD", "II", 30), 812, 431, 4702, 3, 421 * 3600, 9),
        PlayerYear(M, Rank("GOLD", "IV", 62), None, 604, 313, 3120, 1, 312 * 3600, 7),
        PlayerYear(T, Rank("SILVER", "I", 88), Rank("SILVER", "III", 5), 1243, 590, 9120, 0, 655 * 3600, 14),
        PlayerYear(Z, Rank("SILVER", "III", 41), None, 388, 201, 1804, 2, 200 * 3600, 6),
        PlayerYear(N, None, None, 92, 40, 510, 0, 46 * 3600, 5),
    ]
    year = Recap(players, TopChampion("Ahri", 612, 318), Duo((K, T), 21, 48))
    cards, files = await build_recap_cards(year, 2026, LANG)
    await page("recap", None, cards, files)


async def main(only: list[str]) -> None:
    ONLY.update(only)
    if only and "home" not in only:
        HOME_CARDS.clear()
    for lang in LANGUAGES:
        await generate(lang)
        if not only or "home" in only:
            await home_cards(lang)
    if not only or "home" in only:
        await home_art()
    await eutils.close_session()


def animate(image: Image.Image, film: Path, path: Path) -> None:
    """Joue `film` à sa place (FILM_COLOR) dans la capture."""
    place = Image.new("RGB", image.size, FILM_COLOR)
    gaps = ImageChops.difference(image, place).convert("L").point(lambda v: 0 if v else 255)
    box = gaps.getbbox()
    assert box is not None, path.name
    left, top, right, bottom = box
    size = (right - left, bottom - top)
    # Coins arrondis, dessinés en quatre fois plus grand pour des bords lisses.
    mask = Image.new("L", (size[0] * 4, size[1] * 4))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), CARD_RADIUS * 4, 255)
    mask = mask.resize(size, Image.Resampling.LANCZOS)
    image.paste(image.getpixel((image.width - 1, image.height - 1)), box)
    frames, durations = [], []
    for picture in ImageSequence.Iterator(Image.open(film)):
        frame = image.copy()
        frame.paste(picture.convert("RGB").resize(size, Image.Resampling.LANCZOS), (left, top), mask)
        frames.append(frame)
        durations.append(picture.info["duration"])
    save_film(path, frames, durations)


def capture(only: list[str]) -> None:
    """Capture chaque page avec Firefox, recadrée sur le message (x.png en anglais, x.fr.png en français)."""
    firefox = shutil.which("firefox")
    if firefox is None:
        sys.exit("Firefox est nécessaire pour les captures.")
    IMAGES.mkdir(parents=True, exist_ok=True)
    profile = OUT / "firefox-profile"
    profile.mkdir()
    for page_path in sorted(OUT.glob("*/*.html")):
        if only and page_path.stem not in only:
            continue
        lang = page_path.parent.name
        name = page_path.stem if lang == "en" else f"{page_path.stem}.{lang}"
        raw = page_path.parent / f"{page_path.stem}.raw.png"
        subprocess.run(
            [firefox, "--headless", "--no-remote", "--profile", str(profile), "--window-size=700,1400",
             "--screenshot", str(raw), page_path.as_uri()],
            check=True, capture_output=True, timeout=120,
        )  # fmt: skip
        image = Image.open(raw).convert("RGB")
        background = Image.new("RGB", image.size, image.getpixel((image.width - 1, image.height - 1)))
        box = ImageChops.difference(image, background).getbbox()
        assert box is not None, page_path.name
        image = image.crop((0, 0, min(image.width, box[2] + 16), min(image.height, box[3] + 16)))
        if film := FILMS.get((lang, page_path.stem)):
            name += ".webp"
            animate(image, film, IMAGES / name)
        else:
            name += ".png"
            image.save(IMAGES / name, optimize=True)
        print(f"docs/images/{name}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
    capture(sys.argv[1:])
