"""Ligne STORAGE : taille de la base, du cache et du disque."""

from __future__ import annotations

import json
import logging

import audit
from storage import storage_report


def test_rapport_de_stockage(tmp_path) -> None:
    (tmp_path / "botdiff.db").write_bytes(b"x" * 100)
    (tmp_path / "botdiff.db-wal").write_bytes(b"x" * 20)
    (tmp_path / "cache.db").write_bytes(b"x" * 50)
    images = tmp_path / "cache" / "images"
    images.mkdir(parents=True)
    (images / "a.img").write_bytes(b"x" * 7)
    (tmp_path / "divers.txt").write_bytes(b"x" * 3)

    report = storage_report(tmp_path)
    assert report["files"] == {"botdiff.db": 120, "cache.db": 50, "cache/": 7, "autres": 3}
    assert report["disk_total"] >= report["disk_free"] > 0


def test_dossier_vide(tmp_path) -> None:
    assert storage_report(tmp_path)["files"] == {}


def test_ligne_storage(caplog) -> None:
    with caplog.at_level(logging.INFO, logger=audit.logger.name):
        audit.log_storage({"files": {"botdiff.db": 1}, "disk_total": 10, "disk_free": 5})
    message = caplog.records[-1].getMessage()
    assert message.startswith("STORAGE ")
    assert json.loads(message[len("STORAGE ") :])["disk_free"] == 5
