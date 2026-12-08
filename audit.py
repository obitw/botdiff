"""Journal structuré des commandes et des événements du bot.

Chaque commande exécutée (slash ou « $ ») produit une ligne `CMD {json}`, chaque événement notable
(alerte de partie, récap, rappel d'objectifs) une ligne `EVT {json}`, et chaque minute une ligne `RIOT {json}`
résume l'utilisation de l'API Riot (requêtes, codes, quotas de la clé), sur le logger `botdiff.audit`.
Le moniteur (botdiff-monitor) lit ces lignes dans les logs Docker pour l'historique des commandes.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger("botdiff.audit")

MAX_VALUE = 100


def _value(v: Any) -> Any:
    if v is None or isinstance(v, bool | int | float):
        return v
    name = getattr(v, "display_name", None) or getattr(v, "name", None)
    if name is not None and hasattr(v, "id"):  # membre, salon, rôle Discord
        return f"{name} ({v.id})"
    return str(v)[:MAX_VALUE]


def command_options(interaction: Any, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    raw = (
        dict(extra) if extra is not None else dict(vars(getattr(interaction, "namespace", None) or object()))
    )
    return {k: _value(v) for k, v in raw.items() if not k.startswith("_")}


RECEIVED = "botdiff_received"  # instant (monotonic) où le bot a reçu la commande
DISCORD_MS = "botdiff_discord_ms"  # délai entre le clic (côté Discord) et la réception par le bot


PHASES = "botdiff_phases"
# Étapes de la commande en cours (Riot, Data Dragon, préparation, envoi). Le dictionnaire est partagé
# avec les sous-tâches (asyncio.gather copie le contexte, pas le dictionnaire).
_phases: ContextVar[dict[str, Any] | None] = ContextVar("botdiff_phases", default=None)


def start_phases(interaction: Any) -> None:
    extras = getattr(interaction, "extras", None)
    phases: dict[str, Any] = {}
    if isinstance(extras, dict):
        extras[PHASES] = phases
    _phases.set(phases)


@contextmanager
def timed(name: str) -> Iterator[None]:
    """Durée d'une étape séquentielle de la commande en cours (ex. préparation, envoi)."""
    phases = _phases.get()
    started = time.monotonic()
    try:
        yield
    finally:
        if phases is not None:
            phases[f"{name}_ms"] = phases.get(f"{name}_ms", 0) + (time.monotonic() - started) * 1000


@contextmanager
def waiting(name: str) -> Iterator[None]:
    """Temps passé à attendre un service externe : requêtes parallèles comptées une seule fois (durée réelle)."""
    phases = _phases.get()
    if phases is None:
        yield
        return
    inflight = f"_{name}_inflight"
    if not phases.get(inflight):
        phases[f"_{name}_since"] = time.monotonic()
    phases[inflight] = phases.get(inflight, 0) + 1
    phases[f"{name}_calls"] = phases.get(f"{name}_calls", 0) + 1
    try:
        yield
    finally:
        phases[inflight] -= 1
        if not phases[inflight]:
            elapsed = (time.monotonic() - phases[f"_{name}_since"]) * 1000
            phases[f"{name}_ms"] = phases.get(f"{name}_ms", 0) + elapsed


def add_phase(name: str, ms: float) -> None:
    phases = _phases.get()
    if phases is not None:
        phases[f"{name}_ms"] = phases.get(f"{name}_ms", 0) + ms


def _public_phases(interaction: Any) -> dict[str, int]:
    extras = getattr(interaction, "extras", None)
    phases = extras.get(PHASES) if isinstance(extras, dict) else None
    if not phases:
        return {}
    return {k: round(v) for k, v in phases.items() if not k.startswith("_") and isinstance(v, int | float)}


def mark_received(interaction: Any) -> None:
    """À appeler dès la réception d'une commande : sépare le délai Discord du temps de traitement du bot."""
    extras = getattr(interaction, "extras", None)
    if not isinstance(extras, dict) or RECEIVED in extras:
        return
    extras[RECEIVED] = time.monotonic()
    start_phases(interaction)
    created = getattr(interaction, "created_at", None)
    if isinstance(created, datetime):
        extras[DISCORD_MS] = max(0, round((datetime.now(UTC) - created).total_seconds() * 1000))


def _timings(interaction: Any, started: float | None) -> dict[str, int | None]:
    """ms : durée totale vue par l'utilisateur quand on la connaît (sinon le traitement) ;
    bot_ms : traitement par le bot, réponse comprise ; discord_ms : délai avant réception."""
    extras = getattr(interaction, "extras", None)
    extras = extras if isinstance(extras, dict) else {}
    received = started if started is not None else extras.get(RECEIVED)
    bot_ms = round((time.monotonic() - received) * 1000) if received is not None else None
    discord_ms = extras.get(DISCORD_MS)
    created = getattr(interaction, "created_at", None)
    if isinstance(created, datetime):
        total = max(0, round((datetime.now(UTC) - created).total_seconds() * 1000))
    else:
        total = bot_ms
    return {"ms": total, "bot_ms": bot_ms, "discord_ms": discord_ms}


def log_command(
    interaction: Any,
    command: str,
    *,
    source: str,
    status: str = "ok",
    error: BaseException | str | None = None,
    started: float | None = None,
    options: dict[str, Any] | None = None,
) -> None:
    """status : ok | user_error (erreur montrée à l'utilisateur, ex. joueur inconnu) | error (bug)."""
    guild = getattr(interaction, "guild", None)
    user = getattr(interaction, "user", None)
    payload = {
        "cmd": command,
        "src": source,
        "status": status,
        **_timings(interaction, started),
        "phases": _public_phases(interaction),
        "guild_id": getattr(interaction, "guild_id", None),
        "guild": getattr(guild, "name", None),
        "user_id": getattr(user, "id", None),
        "user": getattr(user, "display_name", None) or getattr(user, "name", None),
        "options": command_options(interaction, options),
    }
    if error is not None:
        payload["error"] = (error if isinstance(error, str) else f"{type(error).__name__}: {error}")[:300]
    logger.info("CMD %s", json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str))


def log_event(kind: str, **data: Any) -> None:
    payload = {"type": kind, **{k: _value(v) for k, v in data.items()}}
    logger.info("EVT %s", json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str))


def log_riot(payload: dict[str, Any]) -> None:
    """Statistiques d'utilisation de l'API Riot sur la dernière minute (ligne RIOT {json})."""
    logger.info("RIOT %s", json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str))


def log_storage(payload: dict[str, Any]) -> None:
    """Place occupée sur le disque (ligne STORAGE {json}, toutes les 10 minutes)."""
    logger.info("STORAGE %s", json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str))


def command_name(command: Any) -> str:
    return getattr(command, "qualified_name", None) or getattr(command, "name", None) or "?"
