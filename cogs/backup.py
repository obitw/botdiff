"""Sauvegarde de la base : chaque nuit (et à chaque démarrage), envoyée dans un salon Discord.

Une sauvegarde de plus de 30 jours est supprimée, sauf si elle fait partie des 7 plus récentes.

La copie est faite avec l'API de sauvegarde de SQLite (cohérente même pendant que le bot
écrit), compressée en gzip, puis postée par webhook dans un salon privé (#saves sur le
serveur de dev). Sans la variable BACKUP_WEBHOOK, rien n'est envoyé.

Restauration : voir docs/installation.md.
"""

from __future__ import annotations

import gzip
import io
import logging
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord.ext import commands, tasks

from database import DATA_DIR
from embeds import utils as embed_utils
from leaderboard import TIMEZONE

if TYPE_CHECKING:
    from bot import BotDiff
    from database import Database

logger = logging.getLogger("botdiff.backup")

BACKUP_TIME = dtime(hour=4, tzinfo=TIMEZONE)
BACKUP_DIR = DATA_DIR / "backups"  # sauvegardes faites avant un changement de clé Riot
KEEP_DAYS = 30
KEEP_LAST = 7
FILENAME = re.compile(r"botdiff-(\d{4}-\d{2}-\d{2}-\d{4})\.db\.gz")
MAX_FILE_BYTES = 10 * 1024 * 1024  # limite d'un fichier envoyé par webhook


@dataclass(frozen=True)
class Backup:
    filename: str
    data: bytes  # base SQLite compressée (gzip)
    players: int
    guilds: int
    goals: int
    games: int
    raw_size: int


def _count(conn: sqlite3.Connection, sql: str) -> int:
    try:
        return conn.execute(sql).fetchone()[0]
    except sqlite3.OperationalError:  # table absente (ancienne base)
        return 0


def standalone(raw: bytes) -> bytes:
    """Base en mode classique (rollback journal) : la copie d'une base WAL garde l'en-tête WAL (octets 18 et 19
    à 2), qui empêche de l'ouvrir en mémoire ou sans son fichier -wal. Le contenu est déjà complet."""
    if len(raw) > 19 and raw[18] == 2 and raw[19] == 2:
        fixed = bytearray(raw)
        fixed[18] = fixed[19] = 1
        return bytes(fixed)
    return raw


def make_backup(db: Database, now: datetime) -> Backup:
    """Copie cohérente de la base, compressée, avec quelques chiffres pour le message."""
    copy = sqlite3.connect(":memory:")
    try:
        db.conn.backup(copy)
        raw = standalone(copy.serialize())
        players = _count(copy, "SELECT COUNT(*) FROM tracked_players")
        guilds = _count(copy, "SELECT COUNT(DISTINCT guild_id) FROM tracked_players")
        goals = _count(copy, "SELECT COUNT(*) FROM goals WHERE status = 'active'")
        games = _count(copy, "SELECT COUNT(*) FROM match_results")
    finally:
        copy.close()
    data = gzip.compress(raw, mtime=0)
    filename = f"botdiff-{now:%Y-%m-%d-%H%M}.db.gz"
    return Backup(filename, data, players, guilds, goals, games, len(raw))


def _size(n: int) -> str:
    return f"{n / 1024:.0f} Ko" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} Mo"


def backup_message(backup: Backup, reason: str) -> str:
    return (
        f"💾 **Sauvegarde {reason}** · {backup.players} joueur(s) suivi(s) sur {backup.guilds} serveur(s)"
        f" · {backup.goals} objectif(s) en cours · {backup.games} partie(s) enregistrée(s)\n"
        f"-# Base {_size(backup.raw_size)}, compressée {_size(len(backup.data))}"
    )


def save_backup(backup: Backup, folder: Path) -> Path:
    """Écrit la sauvegarde sur le disque du bot ; le fichier n'apparaît qu'une fois complet."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / backup.filename
    partial = path.with_suffix(".tmp")
    partial.write_bytes(backup.data)
    partial.replace(path)
    return path


class BackupCog(commands.Cog):
    def __init__(self, bot: BotDiff, webhook_url: str | None = None) -> None:
        self.bot = bot
        self.webhook_url = webhook_url if webhook_url is not None else os.getenv("BACKUP_WEBHOOK", "")
        self._startup_done = False

    async def cog_load(self) -> None:
        if not self.webhook_url:
            logger.info("BACKUP_WEBHOOK absent : pas de sauvegarde de la base.")
            return
        self.nightly_backup.start()

    async def cog_unload(self) -> None:
        self.nightly_backup.cancel()

    @tasks.loop(time=BACKUP_TIME)
    async def nightly_backup(self) -> None:
        await self.send_backup("quotidienne")

    @nightly_backup.before_loop
    async def _before(self) -> None:
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        # Une sauvegarde à chaque démarrage (donc après chaque déploiement), une seule fois.
        if self.webhook_url and not self._startup_done:
            self._startup_done = True
            await self.send_backup("au démarrage")

    async def backup_before_key_change(self) -> None:
        """Sur le disque du bot (une erreur doit arrêter la mise à jour), et dans le salon s'il est configuré."""
        path = save_backup(make_backup(self.bot.db, datetime.now(TIMEZONE)), BACKUP_DIR)
        logger.info("Base sauvegardée avant le changement de clé Riot : %s", path)
        if self.webhook_url:
            await self.send_backup("avant le changement de clé Riot")

    async def send_message(self, text: str) -> None:
        """Message dans le salon des sauvegardes, s'il est configuré."""
        if not self.webhook_url:
            return
        try:
            webhook = discord.Webhook.from_url(self.webhook_url, session=embed_utils.get_session())
            await webhook.send(text, allowed_mentions=discord.AllowedMentions.none())
        except (discord.HTTPException, aiohttp.ClientError, TimeoutError, ValueError) as exc:
            logger.error("Impossible d'écrire dans le salon des sauvegardes : %s", exc)

    async def send_backup(self, reason: str) -> bool:
        """Envoie une sauvegarde dans le salon ; False si elle n'a pas pu partir."""
        try:
            backup = make_backup(self.bot.db, datetime.now(TIMEZONE))
        except sqlite3.Error:
            logger.exception("Impossible de copier la base pour la sauvegarde.")
            return False
        if len(backup.data) > MAX_FILE_BYTES:
            logger.error("Sauvegarde trop lourde pour Discord (%s).", _size(len(backup.data)))
            return False
        try:
            webhook = discord.Webhook.from_url(self.webhook_url, session=embed_utils.get_session())
            message = await webhook.send(
                backup_message(backup, reason),
                file=discord.File(io.BytesIO(backup.data), filename=backup.filename),
                allowed_mentions=discord.AllowedMentions.none(),
                wait=True,  # pour connaître l'identifiant du message, et pouvoir le supprimer plus tard
            )
        except (discord.HTTPException, aiohttp.ClientError, TimeoutError, ValueError) as exc:
            logger.error("Impossible d'envoyer la sauvegarde : %s", exc)
            return False
        self.bot.db.add_backup_message(message.id)
        logger.info("Sauvegarde envoyée (%s, %s).", backup.filename, _size(len(backup.data)))
        return True

    # ── Anciennes sauvegardes ───────────────────────────────
    async def prune(self, now: datetime) -> int:
        """Supprime les sauvegardes de plus de 30 jours, sur Discord et sur le disque, sauf les 7 plus récentes.

        Une erreur de Discord arrête tout (exception) : on ne supprime rien sans être sûr de ce qui reste.
        """
        found: list[tuple[datetime, int | Path]] = [
            (datetime.strptime(m[1], "%Y-%m-%d-%H%M").replace(tzinfo=TIMEZONE), path)
            for path in (BACKUP_DIR.iterdir() if BACKUP_DIR.is_dir() else ())
            if (m := FILENAME.fullmatch(path.name))
        ]
        webhook = None
        if self.webhook_url:
            webhook = discord.Webhook.from_url(self.webhook_url, session=embed_utils.get_session())
            ids = self.bot.db.backup_messages() | await self._backups_in_channel(webhook)
            found += [(discord.utils.snowflake_time(i), i) for i in ids]
        found.sort(key=lambda backup: backup[0], reverse=True)

        limit = now - timedelta(days=KEEP_DAYS)
        if not any(at < limit for at, _ in found[KEEP_LAST:]):
            return 0
        kept = deleted = 0
        for at, backup in found:
            if kept < KEEP_LAST:
                # Une sauvegarde supprimée à la main ne compte pas parmi les 7.
                kept += await self._exists(webhook, backup)
            elif at < limit:
                await self._delete(webhook, backup)
                deleted += 1
        if deleted:
            logger.info("%d sauvegarde(s) de plus de %d jours supprimée(s).", deleted, KEEP_DAYS)
        return deleted

    async def _exists(self, webhook: discord.Webhook | None, backup: int | Path) -> bool:
        if isinstance(backup, Path):
            return backup.exists()
        assert webhook is not None
        try:
            await webhook.fetch_message(backup)
        except discord.NotFound:
            self.bot.db.forget_backup_message(backup)
            return False
        return True

    async def _delete(self, webhook: discord.Webhook | None, backup: int | Path) -> None:
        if isinstance(backup, Path):
            backup.unlink(missing_ok=True)
            return
        assert webhook is not None
        try:
            await webhook.delete_message(backup)
        except discord.NotFound:
            pass  # déjà supprimée à la main
        self.bot.db.forget_backup_message(backup)

    async def _backups_in_channel(self, webhook: discord.Webhook) -> set[int]:
        """Sauvegardes trouvées dans le salon : celles envoyées avant que le bot ne retienne leurs messages.

        Il faut que le bot puisse lire le salon et son historique ; sinon, il s'en tient à celles qu'il connaît.
        """
        channel = self.bot.get_channel((await webhook.fetch()).channel_id or 0)
        if not isinstance(channel, discord.TextChannel):
            return set()
        perms = channel.permissions_for(channel.guild.me)
        if not (perms.view_channel and perms.read_message_history):
            return set()
        return {
            message.id
            async for message in channel.history(limit=None)
            if message.webhook_id == webhook.id
            and any(FILENAME.fullmatch(a.filename) for a in message.attachments)
        }


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(BackupCog(bot))
