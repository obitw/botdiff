"""Du rendu des cartes au message envoyé.

Dans un embed, Discord entoure l'image d'une marge grise et d'une barre de couleur. Les cartes dessinées
partent donc en « Components V2 » : l'image seule, sans cadre. Un tel message n'a ni `content` ni embed,
tout son texte est dans des composants.
"""

from __future__ import annotations

from itertools import batched
from typing import Any

import discord

ROW_BUTTONS = 5  # limite de Discord par rangée


def card_message(
    embeds: list[discord.Embed],
    files: list[discord.File],
    view: discord.ui.View | None = None,
    content: str | None = None,
) -> dict[str, Any]:
    """Arguments de `send()` pour des cartes : phrase, images, puis boutons.

    Une carte qui n'a pas pu être dessinée (version texte, voir draw.illustrate) a besoin de son embed :
    le message part alors sous sa forme classique.
    """
    # Un texte de composant notifie les membres cités, contrairement à un embed : une carte ne notifie personne.
    message: dict[str, Any] = {"files": files, "allowed_mentions": discord.AllowedMentions.none()}
    images = {f"attachment://{file.filename}": file for file in files}
    if not embeds or any(embed.image.url not in images for embed in embeds):
        message["embeds"] = embeds
        if content:
            message["content"] = content
        if view is not None:
            message["view"] = view
        return message

    layout = discord.ui.LayoutView(timeout=None)
    if content:
        layout.add_item(discord.ui.TextDisplay(content))
    for embed in embeds:
        if embed.description:
            layout.add_item(discord.ui.TextDisplay(embed.description))
        url = embed.image.url
        assert url is not None
        gallery = discord.ui.MediaGallery()
        gallery.add_item(media=url, description=images[url].description)
        layout.add_item(gallery)
        if embed.footer.text:
            layout.add_item(discord.ui.TextDisplay(f"-# {embed.footer.text}"))
    for buttons in batched(view.children if view else (), ROW_BUTTONS):
        layout.add_item(discord.ui.ActionRow(*buttons))
    message["view"] = layout
    return message
