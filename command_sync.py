"""Synchronisation des commandes slash avec Discord, seulement quand elles ont changé.

`tree.sync()` renvoie toutes les commandes à Discord : lent, et très limité par Discord
(429 si on déploie plusieurs fois de suite). On garde l'empreinte de ce qui a été envoyé
(commandes traduites + identifiant de l'application) et on ne resynchronise que si elle change :
nouvelle commande, option, description ou traduction modifiée, autre bot.

BOTDIFF_FORCE_SYNC=1 force la synchronisation (par exemple si les commandes ont été modifiées
ou supprimées sur Discord par un autre moyen). Supprimer le fichier d'empreinte a le même effet.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from discord import app_commands

logger = logging.getLogger("botdiff.command_sync")


async def command_payload(tree: app_commands.CommandTree) -> list[dict[str, Any]]:
    """Ce que `tree.sync()` envoie à Discord pour les commandes globales."""
    commands = tree.get_commands()
    translator = tree.translator
    if translator:
        return [await command.get_translated_payload(tree, translator) for command in commands]
    return [command.to_dict(tree) for command in commands]


def fingerprint(application_id: int | None, payload: list[dict[str, Any]]) -> str:
    raw = json.dumps(
        {"app": application_id, "commands": payload}, sort_keys=True, ensure_ascii=False, default=str
    )
    return hashlib.sha256(raw.encode()).hexdigest()


async def sync_if_changed(tree: app_commands.CommandTree, path: Path) -> bool:
    """Synchronise si les commandes ont changé depuis la dernière fois. Renvoie True si synchronisé."""
    current = fingerprint(tree.client.application_id, await command_payload(tree))
    force = os.getenv("BOTDIFF_FORCE_SYNC", "").strip() in ("1", "true", "yes")
    try:
        previous = path.read_text().strip()
    except OSError:
        previous = ""
    if previous == current and not force:
        logger.info("Commandes slash inchangées : pas de synchronisation.")
        return False
    await tree.sync()
    try:
        path.write_text(current + "\n")
    except OSError as exc:  # pas grave : on resynchronisera au prochain démarrage
        logger.warning("Empreinte des commandes non enregistrée : %s", exc)
    logger.info("Commandes slash synchronisées.")
    return True
