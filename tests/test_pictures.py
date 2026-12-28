"""Cartes dessinées : polices, tailles, longues listes et version texte de secours."""

from __future__ import annotations

import discord
import pytest
from PIL import Image

from embeds import draw, pictures
from embeds.pictures import GamePicture, GoalRow, LivePlayer, LpRow, Stat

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
    assert pictures.draw_game(_game()).size == (1000, 420)
    art = Image.new("RGBA", (1280, 720), (200, 0, 0, 255))
    with_art = pictures.draw_game(_game(art=art)).getpixel((900, 20))
    assert with_art[0] > 150  # l'illustration est visible à droite…
    assert pictures.draw_game(_game(art=art)).getpixel((20, 300)) == pictures.draw_game(_game()).getpixel(
        (20, 300)
    )  # … et pas sous les textes, à gauche


@pytest.mark.parametrize("count", [1, 2, 5])
def test_alerte_en_game(count) -> None:
    player = LivePlayer("Alice", "Ahri", None, None, "Gold I", None, draw.WIN, draw.BLUE)
    assert pictures.draw_live([player] * count, "ARAM").height <= pictures.MAX_HEIGHT


@pytest.mark.parametrize("count", [1, 7, 8, 25])
def test_longues_listes(count) -> None:
    rows = [LpRow("Alice", "3V 1D", 40 - i * 5, "+40 LP") for i in range(count)]
    lp = pictures.draw_daily_lp("Bilan", 12, "+12 LP", rows)
    goal = GoalRow("Alice", "Gold I", "Platinum IV", None, None, draw.GOLD, -1.4, "")
    goals = pictures.draw_goals("Objectifs", [goal] * min(count, 15))
    # Une image plus haute serait réduite en largeur par Discord : seulement pour les très longues listes.
    assert max(lp.height, goals.height) <= (1000 if count > 8 else 800)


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


async def test_version_texte_en_texte_de_remplacement() -> None:
    embed = discord.Embed(title="Titre", description="### **Ahri** · Victoire\n-# `▓▓░░` 50%", color=1)
    embed.add_field(name="Champ", value="**1**")
    card, (file,) = await ILLUSTRATE(embed, "x", lambda: draw.canvas(100), "Phrase")
    assert (card.description, card.image.url, card.color.value) == ("Phrase", "attachment://x.jpg", 1)
    assert file.description == "Titre\nAhri · Victoire\n50%\nChamp\n1"
    assert Image.open(file.fp).size == (1000, 100)
    embed.description = "x" * 3000
    assert len(draw.alt_text(embed)) == draw.ALT_LIMIT


async def test_dessin_impossible_version_texte_envoyee(caplog) -> None:
    def broken() -> Image.Image:
        raise OSError("police illisible")

    embed = discord.Embed(description="Contenu")
    card, files = await ILLUSTRATE(embed, "x", broken, "Phrase")
    assert files == [] and card.description == "Phrase\n\nContenu"
    assert "impossible à dessiner" in caplog.text
