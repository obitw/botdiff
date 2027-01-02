"""Bot Discord BotDiff : charge les cogs et enregistre les boutons persistants."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

import key_change
from audit import command_name, log_command, log_riot, log_storage, mark_received
from cogs.backup import BackupCog
from command_sync import sync_if_changed
from database import DATA_DIR, Database
from disk_cache import DiskCache
from embeds import images
from embeds import utils as embed_utils
from embeds.predictions import PredictionButton
from embeds.views import ClaimButton, MatchDetailsButton, ProfileButton
from emojis import Emojis
from i18n import DEFAULT_LANGUAGE, CommandTranslator, VariantPicker, language_of_locale
from lolalytics import Lolalytics
from panel import Panels
from riot_api import RiotAPI
from storage import storage_report
from webhooks import PlayerSenders

logger = logging.getLogger("botdiff.bot")

EXTENSIONS = ("cogs.tracking", "cogs.commands", "cogs.mention", "cogs.backup", "cogs.guild_log", "cogs.year")
RIOT_STATS_INTERVAL_S = 60
STORAGE_INTERVAL_S = 600
KEY_CHANGE_RETRY_S = 600
DEFAULT_MAX_PLAYERS = 25  # joueurs suivis par serveur (MAX_PLAYERS_PER_GUILD)


class BotDiff(commands.Bot):
    def __init__(
        self,
        riot_api: RiotAPI,
        db: Database,
        disk: DiskCache | None = None,
        max_players: int = DEFAULT_MAX_PLAYERS,
        **kwargs: Any,
    ) -> None:
        # Aucun intent privilégié : le bot ne reçoit le contenu que des messages qui le mentionnent.
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default(), **kwargs)
        self.riot = riot_api
        self.db = db
        # Joueurs suivis par serveur, 0 = sans limite : chacun coûte au moins une requête Riot par cycle.
        self.max_players = max_players
        # Moyennes par champion et par rang (commande /champion).
        self.disk = disk
        self.lolalytics = Lolalytics(disk)
        # Formulations des messages : tirées au hasard, sans répéter les dernières (par serveur).
        self.variants = VariantPicker()
        # Alertes envoyées au nom du joueur.
        self.senders = PlayerSenders(self)
        # Petites icônes dans le texte (champions, rangs).
        self.icons = Emojis(self)
        # Panneau de chaque serveur, modifié à chaque cycle de suivi.
        self.panels = Panels(self)

    async def setup_hook(self) -> None:
        # Avant la connexion à Discord : aucune commande ni boucle ne tourne pendant le remplacement des PUUID.
        await self._update_puuids()
        for extension in EXTENSIONS:
            await self.load_extension(extension)
        # Boutons persistants : fonctionnent encore après un redémarrage.
        self.add_dynamic_items(ProfileButton, MatchDetailsButton, PredictionButton, ClaimButton)
        await self.tree.set_translator(CommandTranslator())
        self.tree.interaction_check = self._mark_received  # type: ignore[method-assign]
        await sync_if_changed(self.tree, DATA_DIR / "commands.sha256")
        self._riot_stats_task = asyncio.create_task(self._publish_riot_stats())
        self._warm_task = asyncio.create_task(self._warm_caches())
        self._storage_task = asyncio.create_task(self._publish_storage())

    async def _update_puuids(self) -> None:
        """Nouvelle clé Riot : remplace les PUUID enregistrés (voir key_change.py)."""
        if not await self._try_update_puuids():
            self._key_change_task = asyncio.create_task(self._retry_update_puuids())

    async def _try_update_puuids(self) -> bool:
        """False s'il faut réessayer plus tard (Riot en panne). Ce qui reste à faire est noté dans la base."""
        backups = BackupCog(self)
        try:
            report = await key_change.update_puuids(
                self.riot, self.db, self.disk, lambda: backups.backup_before_key_change(DATA_DIR / "backups")
            )
        except Exception:  # le bot démarre quand même
            logger.exception("Mise à jour des PUUID interrompue")
            return False
        if report.started or report.updated:
            await backups.send_message(report.summary())
        return not (report.postponed or report.unsure)

    async def _retry_update_puuids(self) -> None:
        while True:
            await asyncio.sleep(KEY_CHANGE_RETRY_S)
            if await self._try_update_puuids():
                return

    def language_for(self, interaction: discord.Interaction) -> str:
        """Langue de la réponse : celle du serveur, sinon celle du client Discord de l'utilisateur.

        Pas de guild.preferred_locale : il vaut en-US par défaut, même sur beaucoup de serveurs français.
        Sans locale : français.
        """
        saved = self.db.saved_language(interaction.guild_id)
        if saved is not None:
            return saved
        locale = getattr(interaction, "locale", None)
        return language_of_locale(locale) if locale is not None else DEFAULT_LANGUAGE

    async def _warm_caches(self) -> None:
        """Au démarrage, en tâche de fond : icônes (champions, objets, sorts) sur disque, valeurs expirées purgées."""
        try:
            if self.disk is not None:
                self.disk.prune_expired()
                logger.info("Cache disque : %d parties connues.", self.disk.match_count())
            await images.prefetch_icons()
        except Exception:  # un cache froid n'empêche rien de fonctionner
            logger.exception("Préchauffage des caches en échec")

    async def _publish_storage(self) -> None:
        """Toutes les 10 minutes (et une minute après le démarrage) : une ligne STORAGE {json}."""
        await asyncio.sleep(60)
        while True:
            try:
                log_storage(await asyncio.to_thread(storage_report, DATA_DIR))
            except Exception:  # la publication ne doit jamais arrêter le bot
                logger.exception("Place sur le disque non publiée")
            await asyncio.sleep(STORAGE_INTERVAL_S)

    async def _publish_riot_stats(self) -> None:
        """Toutes les minutes : une ligne RIOT {json} (utilisation de l'API et quotas de la clé)."""
        limits = ",".join(f"{n}:{int(w) if w == int(w) else w}" for n, w in self.riot.limiter.limits)
        while True:
            await asyncio.sleep(RIOT_STATS_INTERVAL_S)
            try:
                log_riot({**self.riot.stats.snapshot(), "local_limits": limits})
            except Exception:  # la publication ne doit jamais arrêter le bot
                logger.exception("Statistiques API Riot non publiées")

    @staticmethod
    async def _mark_received(interaction: discord.Interaction) -> bool:
        """Premier point de passage d'une commande slash : on note l'heure de réception (mesure des durées)."""
        mark_received(interaction)
        return True

    async def on_app_command_completion(
        self, interaction: discord.Interaction, command: app_commands.Command | app_commands.ContextMenu
    ) -> None:
        log_command(interaction, command_name(command))

    async def on_message(self, message: discord.Message) -> None:
        """Pas de commandes discord.py classiques : les mentions du bot sont traitées par cogs/mention.py.

        Sinon « @BotDiff help » afficherait en plus l'aide intégrée de discord.py, vide ici (voir /help).
        """

    async def on_ready(self) -> None:
        logger.info("Connecté en tant que %s (ID: %s)", self.user, self.user and self.user.id)

    async def close(self) -> None:
        for name in ("_riot_stats_task", "_warm_task", "_storage_task", "_key_change_task"):
            task = getattr(self, name, None)
            if task is not None:
                task.cancel()
        await super().close()  # décharge les cogs (arrête la boucle de suivi)
        await self.riot.close()
        await self.lolalytics.close()
        await embed_utils.close_session()
        self.db.close()
        if self.disk is not None:
            self.disk.close()
