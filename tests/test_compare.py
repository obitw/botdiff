"""/compare : deux joueurs face à face."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PIL import Image

from embeds import draw
from embeds.compare import Form, _share, build_compare_embed
from embeds.versus import CENTER, ROW_HEIGHT, TOP, Duel, Side, draw_versus
from models import Match, PlayerRef
from ranks import Rank

from .conftest import (
    MATCHES,
    PA,
    PB,
    FakeInteraction,
    card_text,
    embeds_of,
    files_of,
    invoke,
    make_match,
    make_participant,
)

ALICE, BOB = PlayerRef("Alice", "EUW", PA), PlayerRef("Bob", "EUW", PB)


async def test_deux_joueurs_suivis(tracked_bot, cmds) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.compare, it, "Bob", "Alice")
    assert files_of(it.sent[0]) == ["versus.png"]  # une seule carte
    lines = it.sent[0]["content"].split("\n")
    assert lines[0] == "😏 **Alice#EUW** bat **Bob#EUW** de justesse."
    assert lines[1] == "Face-à-face récents : **1** – **0**"  # la même partie, comptée une fois
    assert lines[2:] == ["-# Sur 1 et 1 parties, classées et normales"]
    text = card_text(it.sent[0]["files"][0]).split("\n")
    assert text[0] == "Alice (Ahri · 1 partie) 2 VS Bob (Zed · 1 partie) 0"
    assert text[1:4] == [
        "Rang : Or I · 50 LP / Argent II · 50 LP",
        "Winrate : 100% / 0%",
        "KDA : 6.00 / 6.00",
    ]
    assert text[7] == "Note : – / –"  # équipes incomplètes : parties sans note


async def test_compte_lie_par_defaut(tracked_bot, cmds, db) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.compare, it, "Bob")
    assert "C'est mon compte" in it.sent[0]["content"]
    db.link_discord(PA, it.guild_id, it.user.id)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.compare, it, "Bob")
    assert "Alice (Ahri" in card_text(it.sent[0]["files"][0])


async def test_joueurs_non_suivis_avec_tag(bot, cmds) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.compare, it, "Bob#EUW", "Alice#EUW")
    assert embeds_of(it.sent[0])


async def test_meme_joueur(tracked_bot, cmds) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.compare, it, "alice#euw", "Alice")
    assert "Choisis deux joueurs différents" in it.sent[0]["content"]


async def test_aram_et_remakes_ignores(tracked_bot, cmds, riot) -> None:
    riot.match_ids[PB] = ["EUW1_250"]  # remake
    riot.match_ids[PA] = ["EUW1_400"]  # ARAM
    for opponent, me in (("Bob", "Alice"), ("Alice", "Bob")):
        it = FakeInteraction(tracked_bot)
        await invoke(cmds, cmds.compare, it, opponent, me)
        assert "Aucune classée ni normale dans les 20 dernières parties" in it.sent[0]["content"]


def _form(player: PlayerRef, rank: Rank | None = None, value: float = 1.0, score: float | None = 5.0) -> Form:
    return Form(player, rank, 10, value, value, value, value, value, score, "Ahri", 3)


@pytest.mark.parametrize(
    "left, right, start",
    [
        (_form(ALICE), _form(BOB), "🤝 0 partout"),
        (_form(ALICE), _form(BOB, Rank("IRON", "IV", 0)), "😏 **Bob#EUW** bat **Alice#EUW** de justesse."),
        (_form(ALICE, score=None), _form(BOB, score=0.0), "😏 **Bob#EUW** bat **Alice#EUW** de justesse."),
        (_form(ALICE, value=9.0), _form(BOB), "💪 **Alice#EUW** bat **Bob#EUW** sans trembler."),
        (_form(ALICE), _form(BOB, Rank("GOLD", "I", 0), 9.0, 8.0), "💀 **Bob#EUW** roule sur **Alice#EUW**."),
    ],
)
async def test_verdict(left, right, start) -> None:
    english, _file = await build_compare_embed(left, right, [], "en")
    embed, _file = await build_compare_embed(left, right, [])
    assert "Face-à-face" not in embed.description + english.description
    assert embed.description.startswith(start)


def test_moyennes() -> None:
    parts = [make_participant(PA, 100, True, kills=4, deaths=0, assists=2, damage=10000)]
    other = [make_participant(PA, 200, False, kills=0, deaths=3, assists=0, damage=20000)]
    matches = [Match.from_api(make_match(f"EUW1_{i}", p)) for i, p in enumerate((parts, other))]
    form = Form.of(ALICE, None, matches)
    assert (form.games, form.winrate, form.kda, form.damage) == (2, 50, 2, 15000)
    assert form.cs_per_min == pytest.approx(320 / 60)
    assert form.score is None


async def test_meme_equipe_n_est_pas_un_face_a_face() -> None:
    premade = Match.from_api(MATCHES["EUW1_200"])
    embed, _files = await build_compare_embed(_form(ALICE), _form(BOB), [premade])
    assert "Face-à-face" not in embed.description


def test_champion_le_plus_joue() -> None:
    champions = ("Lux", "MonkeyKing", "MonkeyKing")
    matches = [
        Match.from_api(make_match(f"EUW1_{i}", [make_participant(PA, 100, True, c)]))
        for i, c in enumerate(champions)
    ]
    form = Form.of(ALICE, None, matches)
    assert (form.champion, form.champion_games) == ("MonkeyKing", 2)


async def test_nom_affiche_du_champion() -> None:
    left = replace(_form(ALICE), champion="MonkeyKing")
    _, (file,) = await build_compare_embed(left, _form(BOB), [])
    assert "Wukong · 3 parties" in card_text(file)


def test_barres_de_duel() -> None:
    assert _share(5, 5) == _share(0, 0) == 0.5
    assert _share(10, 0) >= 1 and _share(0, 10) <= 0  # bornées au dessin
    assert 0.5 < _share(7.3, 6.7) < 0.6


async def test_carte_sans_illustration_ni_police(monkeypatch) -> None:
    """Data Dragon injoignable, pseudo hors de la police : la carte est quand même dessinée."""

    async def nothing(url: str) -> None:
        return None

    monkeypatch.setattr("embeds.images.download_image", nothing)
    faker = PlayerRef("페이커", "KR1", PA)
    _, (file,) = await build_compare_embed(_form(faker), _form(BOB, Rank("MASTER", "I", 80)), [])
    assert Image.open(file.fp).size == (2000, 1484)
    assert "Maître · 80 LP" in card_text(file)  # pas de division à partir de Master


def test_carte_barre_vers_le_gagnant_et_textes_entiers(monkeypatch) -> None:
    cut, fit = [], draw.fit

    def spy(text, size, weight, max_width):
        fitted = fit(text, size, weight, max_width)
        if fitted[0] != text:
            cut.append(text)
        return fitted

    monkeypatch.setattr(draw, "fit", spy)
    left = Side("Rebellious Night", "Ahri", "Ahri · 7 parties", 1)
    right = Side("Squeezie du 9393", "Jinx", "Jinx · 9 parties", 1)
    duels = [
        Duel("Rang", "Grandmaster · 1204 LP", "Platine III · 100 LP", 1, 0.7),
        Duel("KDA", "2.00", "4.00", -1, 0.2),
        Duel("Vision", "20", "20", 0, 0.5),
    ]
    img = draw_versus(left, right, duels, (None, None))
    assert cut == []
    for i, green in enumerate(((True, False), (False, True), (False, False))):
        y = TOP + i * ROW_HEIGHT + 50
        assert (
            tuple(
                img.getpixel((x * draw.SCALE, y * draw.SCALE)) == draw.WIN for x in (CENTER - 20, CENTER + 20)
            )
            == green
        )


async def test_autocompletion_avec_le_tag(tracked_bot, cmds) -> None:
    choices = await cmds._full_name_autocomplete(FakeInteraction(tracked_bot), "bo")
    assert [c.value for c in choices] == ["Bob#EUW"]
    assert await cmds._full_name_autocomplete(FakeInteraction(tracked_bot, guild_id=None), "") == []
