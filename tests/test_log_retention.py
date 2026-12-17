"""Logs gardés 30 jours au plus, comme l'annonce la politique de confidentialité.

Docker limite ses logs par taille, pas par durée. Mais le bot écrit une ligne RIOT par minute et une ligne
STORAGE toutes les 10 minutes, même quand il ne se passe rien : la limite est donc atteinte avant 30 jours.
Ce test échoue si la limite devient trop grande, ou si ces lignes deviennent trop courtes ou trop rares.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import audit
from bot import RIOT_STATS_INTERVAL_S, STORAGE_INTERVAL_S
from riot_api import RiotStats

COMPOSE = Path(__file__).resolve().parent.parent / "docker-compose.yml"
DAY_S = 24 * 3600


def docker_size(record: logging.LogRecord) -> int:
    """Taille d'une ligne dans le fichier du pilote json-file de Docker."""
    line = f"00:00:00  {record.levelname:<8}  {record.name}  {record.getMessage()}\n"
    entry = {"log": line, "stream": "stderr", "time": "2026-12-17T16:00:00Z"}
    return len(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode()) + 1


def test_logs_docker_30_jours_au_plus(caplog) -> None:
    text = COMPOSE.read_text(encoding="utf-8")
    assert "driver: json-file" in text
    size = int(re.search(r'max-size: "(\d+)m"', text)[1]) * 1024**2
    files = int(re.search(r'max-file: "(\d+)"', text)[1])

    with caplog.at_level(logging.INFO, logger="botdiff.audit"):
        audit.log_riot(
            {**RiotStats().snapshot(), "local_limits": ""}
        )  # aucune requête : la ligne la plus courte
        audit.log_storage({"files": {}, "disk_total": 1, "disk_free": 1})
    riot, storage = (docker_size(r) for r in caplog.records)
    per_day = riot * DAY_S / RIOT_STATS_INTERVAL_S + storage * DAY_S / STORAGE_INTERVAL_S

    assert size * files / per_day < 29  # un jour de marge
