"""/compare : deux joueurs face à face."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PIL import Image

from embeds.compare import Form, build_compare_embed
from embeds.versus import HEIGHT, WIDTH
from models import Match, PlayerRef
from ranks import TIER_ORDER, Rank

from .conftest import (
    MATCHES,
    PA,
    PB,
    FakeInteraction,
    embeds_of,
    files_of,
    invoke,
    make_match,
    make_participant,
)

ALICE, BOB = PlayerRef("Alice", "EUW", PA), PlayerRef("Bob", "EUW", PB)


def lines_of(it: FakeInteraction) -> list[str]:
    return embeds_of(it.sent[0])[1].description.split("\n")


async def test_deux_joueurs_suivis(tracked_bot, cmds) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.compare, it, "Bob", "Alice")
    poster, table = embeds_of(it.sent[0])
    assert poster.title == "⚔️  Alice#EUW vs Bob#EUW"
    assert poster.image.url == "attachment://versus.jpg"
    assert files_of(it.sent[0]) == ["versus.jpg"]
    alt = it.sent[0]["file"].description
    assert alt == "Alice (Gold I · 50 LP, Ahri · 1 partie) 2 VS Bob (Silver II · 50 LP, Zed · 1 partie) 0"
    lines = lines_of(it)
    assert lines[1] == "    Gold I ◄  Rang     Silver II"
    assert lines[2] == "      100% ◄ Winrate   0%"
    assert lines[3] == "      6.00     KDA     6.00"
    assert lines[7] == "         –    Note     –"  # équipes incomplètes : parties sans note
    assert "🥊 L'un contre l'autre récemment : **1** – **0**" in lines  # la même partie, comptée une fois
    assert lines[-1].startswith("😏 **Alice#EUW** gagne 2 à 0.")
    assert table.footer.text == "Dernières classées et normales : 1 partie contre 1 partie"


async def test_compte_lie_par_defaut(tracked_bot, cmds, db) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.compare, it, "Bob")
    assert "/link" in it.sent[0]["content"]
    db.link_discord(PA, it.guild_id, it.user.id)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.compare, it, "Bob")
    assert embeds_of(it.sent[0])[0].title == "⚔️  Alice#EUW vs Bob#EUW"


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
        (_form(ALICE), _form(BOB, Rank("IRON", "IV", 0)), "😏 **Bob#EUW** gagne 1 à 0"),
        (_form(ALICE, score=None), _form(BOB, score=0.0), "😏 **Bob#EUW** gagne 1 à 0"),
        (_form(ALICE, value=9.0), _form(BOB), "💪 **Alice#EUW** gagne 5 à 0"),
        (_form(ALICE), _form(BOB, Rank("GOLD", "I", 0), 9.0, 8.0), "💀 **Bob#EUW** gagne 7 à 0"),
    ],
)
async def test_verdict(left, right, start) -> None:
    (_, english), _file = await build_compare_embed(left, right, [], "en")
    (_, table), _file = await build_compare_embed(left, right, [])
    assert "🥊" not in table.description + english.description
    assert table.description.split("\n")[-1].startswith(start)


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
    (_, table), _file = await build_compare_embed(_form(ALICE), _form(BOB), [premade])
    assert "🥊" not in table.description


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
    _, file = await build_compare_embed(left, _form(BOB), [])
    assert "Wukong · 3 parties" in file.description


async def test_tableau_assez_etroit_pour_un_telephone() -> None:
    for tier in TIER_ORDER:
        rank = Rank(tier, "III", 1234)
        (_, table), _file = await build_compare_embed(_form(ALICE, rank), _form(BOB, rank, 123456), [])
        assert max(map(len, table.description.split("```")[1].split("\n"))) <= 33


async def test_affiche_sans_illustration_ni_police(monkeypatch) -> None:
    """Data Dragon injoignable, pseudo hors de la police : l'affiche est quand même dessinée."""

    async def nothing(url: str) -> None:
        return None

    monkeypatch.setattr("embeds.images.download_image", nothing)
    faker = PlayerRef("페이커", "KR1", PA)
    _, file = await build_compare_embed(_form(faker), _form(BOB, Rank("MASTER", "I", 80)), [])
    assert Image.open(file.fp).size == (WIDTH, HEIGHT)
    assert "Master · 80 LP" in file.description  # pas de division à partir de Master


async def test_autocompletion_avec_le_tag(tracked_bot, cmds) -> None:
    choices = await cmds._full_name_autocomplete(FakeInteraction(tracked_bot), "bo")
    assert [c.value for c in choices] == ["Bob#EUW"]
    assert await cmds._full_name_autocomplete(FakeInteraction(tracked_bot, guild_id=None), "") == []
