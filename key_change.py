"""Changement de clé Riot : remplace les PUUID enregistrés par ceux de la nouvelle clé.

Riot chiffre les PUUID selon la clé qui les demande : avec une autre, ceux de la base sont refusés (400 « Exception decrypting »). À chaque démarrage, avant la connexion à Discord,
une requête vérifie que la clé actuelle les reconnaît. Sinon :

  1. sauvegarde de la base (data/backups/, et salon des sauvegardes s'il est configuré) ;
  2. cache Riot vidé (il est rempli de PUUID de l'ancienne clé, il se retélécharge) ;
  3. tous les joueurs suivis sont notés « à mettre à jour » dans la table stale_puuids ;
  4. chacun est recherché par son Riot ID, puis son PUUID est remplacé partout, en une transaction.

La table est la mémoire du travail restant : après un arrêt au milieu, le démarrage suivant reprend avec
ceux qui y sont encore. Un joueur introuvable y reste, avec la raison : ses données sont gardées, la boucle
de suivi le saute, et il est retenté à chaque démarrage.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

from audit import log_event
from models import PlayerRef
from riot_api import RiotAPIError

if TYPE_CHECKING:
    from database import Database, TrackedPlayer
    from disk_cache import DiskCache
    from riot_api import RiotAPI

logger = logging.getLogger("botdiff.key_change")

PROBE_DELAYS_S = (2, 10)  # nouvelles tentatives si Riot ne répond pas au démarrage
MAX_FAILURES_IN_A_ROW = 3  # Riot en panne : on s'arrête là, la suite sera reprise plus tard

NOT_FOUND = "not_found"  # aucun compte à ce Riot ID
OTHER_ACCOUNT = "other_account"  # le Riot ID est maintenant celui d'un autre compte


class KeyCheck(Enum):
    KNOWN = "known"
    STALE = "stale"
    UNSURE = "unsure"  # Riot en panne, clé refusée… : on ne touche à rien


@dataclass
class Report:
    started: bool = False  # changement de clé détecté à ce démarrage
    aborted: bool = False  # sauvegarde ou cache en échec : rien n'a été changé
    updated: list[PlayerRef] = field(default_factory=list)
    missing: list[PlayerRef] = field(default_factory=list)
    postponed: int = 0  # Riot n'a pas répondu : à reprendre
    unsure: bool = False  # clé non vérifiée (Riot en panne) : à revérifier

    def summary(self) -> str:
        text = f"🔑 **Changement de clé Riot** · {len(self.updated)} compte(s) mis à jour"
        if self.missing:
            names = ", ".join(p.display for p in self.missing[:20])
            more = f" et {len(self.missing) - 20} autre(s)" if len(self.missing) > 20 else ""
            text += f"\n⚠️ {len(self.missing)} introuvable(s), gardé(s) sans alertes : {names}{more}"
        if self.postponed:
            text += f"\n⏳ {self.postponed} à reprendre (Riot ne répond pas)"
        return text


def is_foreign_puuid(exc: RiotAPIError) -> bool:
    """PUUID obtenu avec une autre clé. À ne pas confondre avec 404 (compte inconnu) ou 401/403 (clé refusée)."""
    return exc.status == 400 and "decrypt" in str(exc).lower()


async def check_puuid(riot: RiotAPI, puuid: str) -> KeyCheck:
    """La clé actuelle reconnaît-elle ce PUUID ?"""
    for delay in (*PROBE_DELAYS_S, None):
        try:
            await riot.get_account_by_puuid(puuid)
            return KeyCheck.KNOWN
        except RiotAPIError as exc:
            if is_foreign_puuid(exc):
                return KeyCheck.STALE
            if exc.status == 404:  # PUUID lisible, mais compte disparu
                return KeyCheck.KNOWN
            if delay is None or exc.status in (401, 403):
                logger.warning("Clé Riot non vérifiée, PUUID laissés tels quels : %s", exc)
                return KeyCheck.UNSURE
        await asyncio.sleep(delay)
    return KeyCheck.UNSURE


async def update_puuids(
    riot: RiotAPI, db: Database, disk: DiskCache | None, backup: Callable[[], Awaitable[None]]
) -> Report:
    """À appeler au démarrage. Avec la même clé : une requête, et rien ne change.

    `backup` doit lever une exception si la sauvegarde n'a pas pu être écrite : rien n'est alors modifié.
    """
    report = Report()
    stale = db.stale_puuids()
    # Le plus ancien joueur déjà à jour : s'il a été ajouté avec une autre clé, il est le premier concerné.
    known = next((p.puuid for p in db.get_all_players() if p.puuid not in stale), None)
    if known is None and disk is not None:
        known = disk.any_puuid()
    if known is not None:
        state = await check_puuid(riot, known)
        if state is KeyCheck.UNSURE:
            report.unsure = True
            return report
        if state is KeyCheck.STALE:
            logger.warning("La clé Riot a changé : mise à jour des PUUID enregistrés.")
            try:
                await backup()
            except (OSError, sqlite3.Error):
                logger.exception(
                    "Sauvegarde impossible : PUUID non mis à jour, nouvel essai au prochain démarrage."
                )
                report.aborted = True
                return report
            if disk is not None and not disk.forget_riot_data():
                logger.error(
                    "Cache Riot non vidé : PUUID non mis à jour, nouvel essai au prochain démarrage."
                )
                report.aborted = True
                return report
            db.mark_all_stale()
            report.started = True
    return await resume(riot, db, disk, report)


async def resume(riot: RiotAPI, db: Database, disk: DiskCache | None, report: Report | None = None) -> Report:
    """Met à jour les joueurs encore notés dans stale_puuids."""
    report = report or Report()
    stale = db.stale_puuids()
    if not stale:
        return report
    if disk is not None and not disk.forget_accounts():  # sinon un Riot ID pourrait rendre un ancien PUUID
        report.postponed = len(stale)
        return report

    rows: dict[str, list[TrackedPlayer]] = {}
    for player in db.get_all_players():
        if player.puuid in stale:
            rows.setdefault(player.puuid, []).append(player)
    failures = 0
    for done, (old, players) in enumerate(rows.items()):
        ref = players[0].ref
        try:
            new = await riot.get_player(ref.riot_id, ref.tag)
            reason = None if new.puuid == old or await _same_player(riot, players, new) else OTHER_ACCOUNT
        except RiotAPIError as exc:
            if exc.status != 404:
                logger.warning("PUUID de %s non mis à jour pour l'instant : %s", ref.display, exc)
                report.postponed += 1
                failures += 1
                if failures >= MAX_FAILURES_IN_A_ROW:
                    report.postponed += len(rows) - done - 1
                    break
                continue
            reason = NOT_FOUND
        failures = 0
        if reason is None:
            db.replace_puuid(old, new.puuid)
            report.updated.append(ref)
        else:
            db.set_stale_reason(old, reason)
            report.missing.append(ref)
            logger.warning(
                "Joueur introuvable avec la nouvelle clé Riot : %s (%s), serveur(s) %s. Gardé, sans alertes.",
                ref.display,
                "aucun compte à ce nom" if reason == NOT_FOUND else "nom repris par un autre compte",
                ", ".join(str(p.guild_id) for p in players),
            )
    logger.info(
        "PUUID mis à jour : %d, introuvables : %d, à reprendre : %d.",
        len(report.updated),
        len(report.missing),
        report.postponed,
    )
    log_event(
        "key_change",
        updated=len(report.updated),
        missing=len(report.missing),
        postponed=report.postponed,
    )
    return report


async def _same_player(riot: RiotAPI, players: list[TrackedPlayer], new: PlayerRef) -> bool:
    """Le compte trouvé a-t-il joué la dernière partie connue du joueur ?

    Un pseudo libéré peut être repris par quelqu'un d'autre : sans cette vérification, il hériterait de ses
    LP et de ses objectifs. Sans partie connue, ou si Riot ne l'a plus, on se fie au Riot ID.
    """
    match_id = next((p.last_match_id for p in players if p.last_match_id), None)
    if match_id is None:
        return True
    try:
        match = await riot.get_match(match_id)
    except RiotAPIError as exc:
        if exc.status == 404:
            return True
        raise
    except (KeyError, TypeError, ValueError):  # partie illisible : rien à comparer
        return True
    return match.participant(new.puuid) is not None
