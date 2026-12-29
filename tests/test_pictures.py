"""Cartes dessinées : polices, tailles, longues listes et version texte de secours."""

from __future__ import annotations

import discord
import pytest
from PIL import Image, ImageChops

from embeds import draw, pictures
from embeds.pictures import Badge, GamePicture, GoalRow, LivePlayer, LpRow, Opponent, Stat

FIT = draw.fit
ILLUSTRATE = draw.illustrate  # la vraie : no_network en met une version enregistrée


def test_polices_fournies() -> None:
    for weight in (draw.TITLE, draw.BOLD, draw.TEXT):
        assert (draw.FONTS_DIR / f"BarlowCondensed-{weight}.ttf").exists()
    assert (draw.FONTS_DIR / "OFL.txt").exists()  # licence de la police


def test_caractere_absent_de_la_police() -> None:
    main = str(draw.FONTS_DIR / "BarlowCondensed-Bold.ttf")
    assert all(draw._covers(main, char) for char in "Éœ·−–…×%' ")
    assert not draw._covers(main, "한")
    # Chaque morceau garde son texte, quelle que soit la police trouvée.
    assert "".join(run for run, _ in draw._runs("Kaelis 한글", 40, draw.BOLD)) == "Kaelis 한글"


def test_texte_trop_long() -> None:
    assert draw.fit("Court", 40, draw.BOLD, 500) == ("Court", 40)
    text, size = draw.fit("W" * 40, 60, draw.BOLD, 200)
    assert text.endswith("…") and size == 40
    assert draw.text_width(text, size, draw.BOLD) <= 200


def _game(**changes) -> GamePicture:
    stats = [Stat("KDA", "24 / 13 / 31"), Stat("Dégâts", "131,840"), Stat("Vision", "122")] * 2
    values = dict(
        player="W" * 16, champion="Aurelion Sol", result="Défaite", color=draw.LOSS, context="Classée Solo/Duo",
        stats=stats, streak="12 défaites d'affilée", streak_color=draw.LOSS, art=None, spells=[], items=[],
        position=None, emblem=None, rank="", lp="",
    )  # fmt: skip
    return GamePicture(**{**values, **changes})


def test_carte_de_partie_sans_aucune_image() -> None:
    assert pictures.draw_game(_game()).size == (2000, 840)
    art = Image.new("RGBA", (1280, 720), (200, 0, 0, 255))
    with_art = pictures.draw_game(_game(art=art)).getpixel((1800, 40))
    assert with_art[0] > 150  # l'illustration est visible à droite…
    assert pictures.draw_game(_game(art=art)).getpixel((40, 600)) == pictures.draw_game(_game()).getpixel(
        (40, 600)
    )  # … et pas sous les textes, à gauche


def test_carte_de_partie_avec_badges_et_adversaire() -> None:
    badges = [Badge("10e", draw.LOSS), Badge("DOUBLÉ", draw.SILVER)]
    rival = Opponent("Nunu et Willump", None, "28 / 12 / 34", badges)
    img = pictures.draw_game(_game(badges=badges, opponent=rival))
    assert img.size == (2000, 984)
    # Même avec le nom le plus long, rien ne sort du cadre.
    for x in range((pictures.RIGHT + 4) * draw.SCALE, img.width):
        column = [img.getpixel((x, y)) for y in range(404 * draw.SCALE, 470 * draw.SCALE)]
        assert max(max(pixel) for pixel in column) < 60
    assert pictures.draw_game(_game(opponent=Opponent("Vi", None, "0 / 0 / 0", []))).height == 984


def test_role_sur_la_carte_de_partie() -> None:
    role = Image.new("RGBA", (60, 60), (255, 0, 0, 255))
    red = lambda img, x, y: img.getpixel((x * draw.SCALE, y * draw.SCALE)) == (255, 0, 0)  # noqa: E731
    rival = Opponent("Vi", None, "0 / 0 / 0", [])
    ranked = _game(
        position=role, emblem=Image.new("RGBA", (60, 60), (0, 0, 255, 255)), rank="Or I", opponent=rival
    )
    assert red(pictures.draw_game(ranked), draw.MARGIN + 38, 436)  # avant « VS »
    assert red(pictures.draw_game(_game(position=role)), pictures.RIGHT - 34, 351)  # sans adversaire


def test_rang_jamais_sur_l_adversaire() -> None:
    emblem = Image.new("RGBA", (60, 60), (0, 0, 255, 255))

    def emblem_right(rival: Opponent) -> int:
        img = pictures.draw_game(_game(rank="Platine IV", lp="35 LP", emblem=emblem, opponent=rival))
        return max(x for x in range(pictures.WIDTH) if img.getpixel((x * draw.SCALE, 702)) == (0, 0, 255))

    # Texte sous l'emblème ; à côté si l'adversaire prend toute la ligne.
    assert emblem_right(Opponent("Zed", None, "8 / 7 / 4", [])) < pictures.RIGHT - 30
    long = Opponent(
        "Nunu et Willump", None, "28 / 12 / 34", [Badge("10e", draw.LOSS), Badge("DOUBLÉ", draw.SILVER)]
    )
    assert emblem_right(long) > pictures.RIGHT


def test_badges_dans_le_coin() -> None:
    plain, badged = (
        pictures.draw_game(_game(streak=None)),
        pictures.draw_game(_game(streak=None, badges=[Badge("1er", draw.GOLD)])),
    )
    changed = ImageChops.difference(plain, badged).crop((0, 80 * draw.SCALE, *plain.size)).getbbox()
    assert changed is None or changed[0] > 800 * draw.SCALE  # rien à côté du nom du champion


@pytest.mark.parametrize("count", [1, 2, 5])
def test_alerte_en_game(count) -> None:
    player = LivePlayer("Alice", "Ahri", None, None, "Gold I", None, draw.WIN, draw.BLUE)
    assert pictures.draw_live([player] * count, "ARAM").height <= pictures.MAX_HEIGHT * draw.SCALE


@pytest.mark.parametrize("count", [1, 7, 8, 25])
def test_longues_listes(count) -> None:
    rows = [LpRow("Alice", "3V 1D", 40 - i * 5, "+40 LP") for i in range(count)]
    lp = pictures.draw_daily_lp("Bilan", 12, "+12 LP", rows)
    goal = GoalRow("Alice", "Gold I", "Platinum IV", None, None, draw.GOLD, -1.4, "")
    goals = pictures.draw_goals("Objectifs", [goal] * min(count, 15))
    # Une image plus haute serait réduite en largeur par Discord : seulement pour les très longues listes.
    assert max(lp.height, goals.height) <= (1000 if count > 8 else 800) * draw.SCALE


@pytest.mark.parametrize("count", [1, 5, 6, 15])
@pytest.mark.parametrize("note", ["", "+24 LP depuis hier"])
def test_objectifs_pseudos_et_rangs_entiers(count, note, monkeypatch) -> None:
    cut = []

    def fit(text, size, weight, max_width):
        fitted = FIT(text, size, weight, max_width)
        if fitted[0] != text:
            cut.append(text)
        return fitted

    monkeypatch.setattr(draw, "fit", fit)
    emblem = Image.new("RGBA", (100, 100))
    # Pseudo de 16 caractères larges et rangs les plus longs.
    longest = GoalRow("W" * 16, "Platinum III 100 LP", "Platinum III", emblem, emblem, draw.GOLD, -1.5, note)
    pictures.draw_goals("Objectifs du serveur", [longest] * count)
    assert cut == []


async def test_carte_en_double_resolution_sans_badge_alt() -> None:
    embed = discord.Embed(title="Titre", description="Contenu", color=1)
    card, (file,) = await ILLUSTRATE(embed, "x", lambda: draw.canvas(100), "Phrase")
    assert (card.description, card.image.url, card.color.value) == ("Phrase", "attachment://x.png", 1)
    assert file.description is None  # sinon Discord affiche « ALT » sur l'image
    assert Image.open(file.fp).size == (2000, 200)


async def test_dessin_impossible_version_texte_envoyee(caplog) -> None:
    def broken() -> Image.Image:
        raise OSError("police illisible")

    embed = discord.Embed(description="Contenu")
    card, files = await ILLUSTRATE(embed, "x", broken, "Phrase")
    assert files == [] and card.description == "Phrase\n\nContenu"
    assert "impossible à dessiner" in caplog.text
