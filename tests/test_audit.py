"""Journal structuré des commandes (lignes « CMD {json} ») lu par le moniteur."""

from __future__ import annotations

import json
import logging
import types

import pytest

from audit import command_options, log_command, log_event
from riot_api import RiotAPIError

from .conftest import FakeInteraction, invoke  # noqa: F401


def records(caplog: pytest.LogCaptureFixture, kind: str = "CMD") -> list[dict]:
    out = []
    for r in caplog.records:
        if r.name == "botdiff.audit" and r.getMessage().startswith(kind + " "):
            out.append(json.loads(r.getMessage()[len(kind) + 1 :]))
    return out


def test_format(caplog, bot) -> None:
    caplog.set_level(logging.INFO, "botdiff.audit")
    member = types.SimpleNamespace(id=7, display_name="Bob")
    it = FakeInteraction(bot, membre=member, rank="GOLD")
    it.user.display_name = "Alice"
    it.guild.name = "Serveur test"
    log_command(it, "goal set")
    (cmd,) = records(caplog)
    assert cmd["cmd"] == "goal set" and cmd["src"] == "slash" and cmd["status"] == "ok"
    assert cmd["user"] == "Alice" and cmd["guild"] == "Serveur test" and cmd["user_id"] == 42
    assert cmd["options"] == {"membre": "Bob (7)", "rank": "GOLD"}
    assert "error" not in cmd


def test_options_from_namespace(bot) -> None:
    it = FakeInteraction(bot, riot_id="x" * 300, tag=None)
    assert command_options(it) == {"riot_id": "x" * 100, "tag": None}


def test_event(caplog) -> None:
    caplog.set_level(logging.INFO, "botdiff.audit")
    log_event("match_alert", match_id="EUW1_1", players=["A#EUW"])
    assert records(caplog, "EVT") == [{"type": "match_alert", "match_id": "EUW1_1", "players": "['A#EUW']"}]


async def test_slash_errors_are_journaled(caplog, bot, cmds) -> None:
    caplog.set_level(logging.INFO, "botdiff.audit")
    await invoke(cmds, cmds.history, FakeInteraction(bot), "Inconnu", None)
    (cmd,) = records(caplog)
    assert cmd["cmd"] == "history" and cmd["src"] == "slash" and cmd["status"] == "user_error"
    assert cmd["error"]  # clé du message montré à l'utilisateur


@pytest.mark.parametrize(
    ("status", "expected", "error"),
    [(404, "user_error", "error_not_found"), (503, "error", "RiotAPIError: Riot API 503: boom")],
)
async def test_compte_introuvable_n_est_pas_un_bug(caplog, bot, cmds, riot, status, expected, error) -> None:
    async def get_player(*_args):
        raise RiotAPIError(status, "boom")

    riot.get_player = get_player
    caplog.set_level(logging.INFO)
    await invoke(cmds, cmds.add, FakeInteraction(bot), "Inconnu", "EUW")
    (cmd,) = records(caplog)
    assert (cmd["status"], cmd["error"]) == (expected, error)
    assert any(r.levelno == logging.ERROR for r in caplog.records) is (expected == "error")


async def test_durees_separees_discord_et_bot(caplog, bot) -> None:
    import asyncio
    from datetime import UTC, datetime, timedelta

    from audit import mark_received

    caplog.set_level(logging.INFO, "botdiff.audit")
    it = FakeInteraction(bot)
    it.extras = {}
    it.created_at = datetime.now(UTC) - timedelta(milliseconds=300)  # clic 300 ms avant la réception
    mark_received(it)
    await asyncio.sleep(0.05)  # traitement
    log_command(it, "goal all")
    (cmd,) = records(caplog)
    assert 250 <= cmd["discord_ms"] <= 400
    assert 50 <= cmd["bot_ms"] < 250
    assert cmd["ms"] >= cmd["discord_ms"] + cmd["bot_ms"] - 5


async def test_detail_par_etape_d_un_profil(caplog, tracked_bot, cmds) -> None:
    from audit import mark_received

    caplog.set_level(logging.INFO, "botdiff.audit")
    it = FakeInteraction(tracked_bot)
    it.extras = {}
    mark_received(it)
    await invoke(cmds, cmds.profile, it, "Alice", None)
    log_command(it, "profile")
    (cmd,) = records(caplog)
    phases = cmd["phases"]
    assert "build_ms" in phases and "send_ms" in phases  # le faux client Riot ne passe pas par HTTP
    assert not any(k.startswith("_") for k in phases)  # compteurs internes non publiés


async def test_requetes_paralleles_comptees_une_fois() -> None:
    import asyncio

    from audit import _phases, waiting

    phases: dict = {}
    _phases.set(phases)

    async def call():
        with waiting("riot"):
            await asyncio.sleep(0.05)

    await asyncio.gather(*(call() for _ in range(5)))
    assert phases["riot_calls"] == 5
    assert 40 <= phases["riot_ms"] < 150  # durée réelle, pas 5 × 50 ms
