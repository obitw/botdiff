"""Envoi des cartes : images sans cadre (Components V2), et embed classique en secours."""

from __future__ import annotations

import io
import types

import discord
import pytest
from PIL import Image

from embeds import draw
from embeds.message import card_message
from embeds.views import MatchDetailsButton, MatchDetailsView, ProfileButton
from models import PlayerRef

from .conftest import button_labels, texts_of

TYPES = discord.ComponentType


def _card(name: str, text: str | None = None) -> tuple[discord.Embed, discord.File]:
    embed = discord.Embed(description=text)
    embed.set_image(url=f"attachment://{name}.jpg")
    return embed, discord.File(io.BytesIO(b"x"), filename=f"{name}.jpg", description=f"alt {name}")


def _types(message: dict) -> list[discord.ComponentType]:
    return [item.type for item in message["view"].children]


def test_une_image_par_carte_sans_embed() -> None:
    (a, file_a), (b, file_b) = _card("a", "Verdict"), _card("b")
    b.set_footer(text="ARAM")
    message = card_message([a, b], [file_a, file_b], content="Phrase")
    assert "embeds" not in message and "content" not in message
    # Une galerie par image : dans une seule, Discord les mettrait côte à côte, recadrées.
    text, gallery = TYPES.text_display, TYPES.media_gallery
    assert _types(message) == [text, text, gallery, gallery, text]
    assert texts_of(message) == ["Phrase", "Verdict", "-# ARAM"]
    items = [item for child in message["view"].children if child.type is gallery for item in child.items]
    assert [(i.media.url, i.description) for i in items] == [
        ("attachment://a.jpg", "alt a"),
        ("attachment://b.jpg", "alt b"),
    ]


def test_aucune_notification() -> None:
    embed, file = _card("a", "<@1> @everyone")
    assert card_message([embed], [file])["allowed_mentions"].to_dict() == {"parse": []}


def test_boutons_cinq_par_rangee() -> None:
    embed, file = _card("a")
    players = [PlayerRef(f"J{i}", "EUW", f"puuid-{i}") for i in range(5)]
    message = card_message([embed], [file], MatchDetailsView("EUW1_1", players))
    assert button_labels(message) == ["J0", "J1", "J2", "J3", "J4", "Détails"]
    rows = [c for c in message["view"].to_components() if c["type"] == TYPES.action_row.value]
    assert [len(row["components"]) for row in rows] == [5, 1]


def test_carte_non_dessinee_embed_classique() -> None:
    drawn, file = _card("a")
    text = discord.Embed(description="Contenu")
    view = MatchDetailsView("EUW1_1", [PlayerRef("J", "EUW", "p")])
    message = card_message([drawn, text], [file], view, "Phrase")
    assert (message["content"], message["embeds"]) == ("Phrase", [drawn, text])
    assert message["view"] is view and message["files"] == [file]


@pytest.mark.parametrize(
    ("button", "custom_id"), [(ProfileButton, "profile:abc"), (MatchDetailsButton, "details:EUW1_1")]
)
async def test_boutons_retrouves_apres_un_redemarrage(monkeypatch, button, custom_id) -> None:
    """discord.py relit le message reçu avec le clic pour y retrouver le bouton."""
    clicked = []

    async def callback(self, interaction) -> None:
        clicked.append(self.custom_id)

    monkeypatch.setattr(button, "callback", callback)
    embed, file = _card("a", "Phrase")
    view = MatchDetailsView("EUW1_1", [PlayerRef("J", "EUW", "abc")])
    sent = card_message([embed], [file], view)["view"].to_components()
    for component in sent:  # Discord complète l'image avec ses vraies adresses
        for item in component.get("items", ()):
            item["media"] |= {"proxy_url": "", "height": 1, "width": 1}
    state = types.SimpleNamespace()
    components = [discord.components._component_factory(data, state) for data in sent]
    flags = discord.MessageFlags(components_v2=True)
    interaction = types.SimpleNamespace(
        message=types.SimpleNamespace(components=components, flags=flags),
        data={"custom_id": custom_id, "component_type": 2},
    )
    store = discord.ui.view.ViewStore(state)
    match = button.__discord_ui_compiled_template__.fullmatch(custom_id)
    await store.schedule_dynamic_item_call(2, button, interaction, custom_id, match)
    assert clicked == [custom_id]


async def test_barre_de_couleur_dans_l_image() -> None:
    embed = discord.Embed(description="Contenu", color=0x2ECC71)
    _, (file,) = await draw.illustrate(embed, "x", lambda: draw.canvas(100))
    img = Image.open(file.fp)
    edge = img.getpixel((2, 50))
    assert all(abs(a - b) <= 4 for a, b in zip(edge, (0x2E, 0xCC, 0x71), strict=True))
    assert max(img.getpixel((draw.EDGE + 12, 50))) < 90  # le fond sombre reprend juste après
