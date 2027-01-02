"""Tests des alertes animées : montée, descente, objectif atteint, tilt, pentakill et podium."""

from __future__ import annotations

import asyncio
import io
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime

import discord
import pytest
from PIL import Image

import embeds.alerts as alerts
import embeds.animation as animation
import embeds.cards as cards
from database import PlayerResults
from embeds import draw, images
from embeds.alerts import build_goal_reached_card, build_rank_change_card
from embeds.cards import build_game_card
from embeds.draw import draw_animation
from embeds.leaderboard import build_week_cards
from embeds.message import card_message
from leaderboard import TIMEZONE, Week
from models import Match
from ranks import Rank

from .conftest import MATCHES, PA, PB

GOLD, PLATINUM = Rank("GOLD", "I"), Rank("PLATINUM", "IV")
real_play = animation.play  # remplacé pendant les tests, voir no_network


async def test_animation_complete(monkeypatch) -> None:
    """La première image est la seule visible quand les animations sont coupées : c'est l'état final."""
    monkeypatch.setattr(animation, "play", real_play)
    (embed,), (file,) = await build_goal_reached_card("Bravo", PLATINUM, "fr", "Ahri")
    assert embed.description == "Bravo" and embed.image.url == "attachment://goal_reached.webp"
    img = Image.open(file.fp)
    assert img.format == "WEBP" and img.size == (1500, 600) and img.n_frames > 40
    assert file.fp.getbuffer().nbytes < 6_000_000
    first = img.convert("RGB").getpixel((750, 537))  # au milieu de la barre
    img.seek(img.n_frames - 1)
    last = img.convert("RGB").getpixel((750, 537))
    img.seek(5)
    start = img.convert("RGB").getpixel((1050, 537))
    assert max(abs(a - b) for a, b in zip(first, last, strict=True)) < 12
    assert sum(first) > sum(start) + 150  # pleine à la fin, vide au début


@pytest.mark.parametrize("old, new, promoted", [(GOLD, PLATINUM, True), (PLATINUM, GOLD, False)])
async def test_changement_de_tier(old, new, promoted) -> None:
    _, (file,) = await build_rank_change_card("Texte", old, new, promoted, "fr")
    assert file.filename == "rank_change.webp" and Image.open(file.fp).size == (1500, 600)


async def test_phrase_seule_si_le_dessin_echoue(monkeypatch) -> None:
    def broken(*_args) -> None:
        raise ValueError("dessin impossible")

    monkeypatch.setattr(alerts, "animate_goal", broken)
    embeds, files = await build_goal_reached_card("Bravo", PLATINUM, "fr")
    assert (embeds, files) == ([], [])
    assert card_message(embeds, files, content="Bravo")["content"] == "Bravo"


async def test_carte_fixe_si_l_animation_echoue(monkeypatch) -> None:
    def broken(*_args, **_kwargs) -> None:
        raise ValueError("dessin impossible")

    monkeypatch.setattr(cards, "animate_tilt", broken)
    match = Match.from_api(MATCHES["EUW1_300"])
    _, (file,) = await build_game_card(match, match.participant(PB), "match_0", streak=-4)
    assert file.filename == "match_0.png" and Image.open(file.fp).format == "PNG"


@pytest.mark.parametrize("streak, name", [(-3, "png"), (-4, "webp"), (-5, "png"), (4, "png")])
async def test_carte_animee_a_la_4e_defaite(streak, name) -> None:
    match = Match.from_api(MATCHES["EUW1_300"])
    _, (file,) = await build_game_card(match, match.participant(PB), "match_0", streak=streak)
    assert file.filename == f"match_0.{name}"


@pytest.mark.parametrize("kills, name", [(4, "match_0.png"), (5, "match_0.webp"), (8, "match_0.webp")])
async def test_carte_animee_pour_un_pentakill(kills, name) -> None:
    match = Match.from_api(MATCHES["EUW1_200"])
    player = replace(match.participant(PA), largest_multi_kill=kills)
    _, (file,) = await build_game_card(match, player, "match_0")
    assert file.filename == name


@pytest.mark.parametrize("animated, name", [(True, "leaderboard.webp"), (False, "leaderboard.png")])
async def test_podium_anime_seulement_dans_le_recap_du_lundi(animated, name) -> None:
    """/leaderboard doit répondre vite : sa carte reste fixe. Moins de trois joueurs ne gêne pas."""
    results = [PlayerResults("Alice", "EUW", PA, 5, 3), PlayerResults("Bob", "EUW", PB, 2, 0)]
    week = Week.containing(datetime(2026, 12, 7, tzinfo=TIMEZONE))
    _, (file,) = await build_week_cards(results, [], week, "Classement", "fr", animated=animated)
    assert file.filename == name


def test_images_dessinees_une_par_une() -> None:
    """Gardées toutes ensemble, elles rempliraient la mémoire du conteneur."""
    drawn: list[weakref.ref[Image.Image]] = []
    most = 0

    def frame(n: float) -> Image.Image:
        nonlocal most
        img = Image.new("RGB", (40, 20), (round(n * 8), 0, 0))
        drawn.append(weakref.ref(img))
        most = max(most, sum(ref() is not None for ref in drawn))
        return img

    film = Image.open(real_play(frame, 30))
    assert film.n_frames == 45 and most <= 6
    film.seek(0)
    assert film.convert("RGB").getpixel((20, 10))[0] > 200  # l'état final d'abord
    film.seek(4)
    assert film.convert("RGB").getpixel((20, 10))[0] < 20  # puis le début


def test_une_animation_a_la_fois() -> None:
    running = most = 0

    def render() -> io.BytesIO:
        nonlocal running, most
        running += 1
        most = max(most, running)
        time.sleep(0.02)
        running -= 1
        return io.BytesIO()

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(draw_animation, [render] * 4))
    assert most == 1


@pytest.mark.parametrize("promoted", [True, False])
async def test_champion_joue_dans_l_image(monkeypatch, promoted) -> None:
    """Son illustration est à droite ; si elle manque, l'animation est dessinée sans."""
    asked: list[str | None] = []

    async def art(champion: str | None) -> Image.Image | None:
        asked.append(champion)
        return Image.new("RGB", (1280, 720), (0, 200, 0)) if champion else None

    monkeypatch.setattr(images, "champion_art", art)
    shown = []
    for champion in ("Ahri", None):
        _, (file,) = await build_rank_change_card("Texte", GOLD, PLATINUM, promoted, "fr", champion)
        shown.append(Image.open(file.fp).convert("RGB").getpixel((1300, 60)))
    assert asked == ["Ahri", None]
    with_art, without = shown
    if promoted:
        assert with_art[1] > 150 > 60 > without[1]
    else:  # en gris après une descente
        assert with_art[1] > without[1] + 20 and max(with_art) - min(with_art) < 25


async def test_une_seule_carte_dessinee_a_la_fois(monkeypatch) -> None:
    """Et la mémoire est rendue après chacune : le conteneur du bot n'a que 256 Mo."""
    drawing = most = released = 0

    def render() -> Image.Image:
        nonlocal drawing, most
        drawing += 1
        most = max(most, drawing)
        time.sleep(0.02)
        drawing -= 1
        return Image.new("RGB", (40, 20))

    def release() -> None:
        nonlocal released
        released += 1

    monkeypatch.setattr(draw, "_release_memory", release)
    cards = await asyncio.gather(*(draw.illustrate(discord.Embed(), "carte", render) for _ in range(4)))
    assert most == 1 and released == 4
    assert all(files for _, files in cards)
