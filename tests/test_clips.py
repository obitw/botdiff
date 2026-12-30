"""Clips des multi-kills : choix de l'action, données envoyées au service, message posté."""

from __future__ import annotations

import asyncio
import copy
import logging

import pytest
from aiohttp import web

import clips
from clips import ClipError, ClipService, best_multi_kill, build_job, clip_candidates
from models import Match

from .conftest import GUILD_ID, MATCHES, PA, PB, files_of, make_match, make_participant

LABELS = {"player": "Alice", "score": "{kills} kills", "note": "reconstitution"}


def make_clip_match(match_id: str = "EUW1_900", mode: str = "CLASSIC", multi: int = 3) -> dict:
    data = make_match(
        match_id,
        [
            {**make_participant(PA, 100, True), "largestMultiKill": multi},
            {**make_participant(PB, 100, True, "Lux"), "largestMultiKill": 1},
            *(make_participant(f"enemy-{i}", 200, False, "Garen") for i in range(3)),
        ],
    )
    data["info"]["gameMode"] = mode
    return data


def damage(source: int, name: str = "ahriq", slot: int = 0, amount: int = 300) -> dict:
    return {
        "participantId": source,
        "name": "Ahri" if source else "SRU_Dragon_Fire",
        "spellName": name,
        "spellSlot": slot,
        "basic": False,
        "physicalDamage": 0,
        "magicDamage": amount,
        "trueDamage": 0,
    }


def kill(t: int, killer: int, victim: int, **extra) -> dict:
    return {
        "type": "CHAMPION_KILL",
        "timestamp": t,
        "killerId": killer,
        "victimId": victim,
        "position": {"x": 5000 + victim, "y": 6000},
        "bounty": 300,
        "shutdownBounty": 100,
        "victimDamageReceived": [damage(killer)],
        "victimDamageDealt": [damage(killer, "garene", 2, 50)],
        **extra,
    }


def special(t: int, killer: int, length: int) -> dict:
    return {
        "type": "CHAMPION_SPECIAL_KILL",
        "killType": "KILL_MULTI",
        "multiKillLength": length,
        "timestamp": t,
        "killerId": killer,
        "position": {"x": 4900, "y": 5900},
    }


def make_timeline(events: list[dict], minutes: int = 12) -> dict:
    puuids = [PA, PB, "enemy-0", "enemy-1", "enemy-2"]
    frame = {"level": 11, "championStats": {"healthMax": 2100}, "position": {"x": 1000, "y": 2000}}
    frames = [
        {
            "timestamp": minute * 60_000,
            "events": [e for e in events if minute * 60_000 - 60_000 < e["timestamp"] <= minute * 60_000],
            "participantFrames": {str(i): copy.deepcopy(frame) for i in range(1, 6)},
        }
        for minute in range(minutes + 1)
    ]
    participants = [{"participantId": i, "puuid": p} for i, p in enumerate(puuids, 1)]
    return {"info": {"frames": frames, "participants": participants}}


TRIPLE = [
    kill(30_000, 3, 1),  # bien avant : compte dans le score, sans le détail des dégâts
    kill(600_000, 1, 3),
    kill(604_000, 1, 4),
    special(604_000, 1, 2),
    kill(609_000, 1, 5),
    special(609_000, 1, 3),
]


# ── Choix de l'action ───────────────────────────────────────
def test_candidats() -> None:
    match = Match.from_api(make_clip_match())
    assert clip_candidates(match, {PA, PB}) == [PA]
    assert clip_candidates(match, {PB}) == []
    assert clip_candidates(Match.from_api(make_clip_match(multi=2)), {PA}) == []
    assert clip_candidates(Match.from_api(make_clip_match(mode="ARAM")), {PA}) == []


def test_plus_gros_multi_kill_puis_le_dernier() -> None:
    multi = best_multi_kill(make_timeline(TRIPLE), {PA})
    assert multi is not None
    assert (multi.puuid, multi.kills) == (PA, (600_000, 604_000, 609_000))

    # Un triple plus tardif est préféré, même s'il est d'un autre joueur suivi.
    later = [kill(700_000 + i, 2, 3 + i) for i in range(3)] + [special(700_002, 2, 3)]
    timeline = make_timeline(TRIPLE + later)
    assert best_multi_kill(timeline, {PA, PB}).puuid == PB
    assert best_multi_kill(timeline, {PA}).puuid == PA
    assert best_multi_kill(timeline, {"enemy-0"}) is None
    assert best_multi_kill(make_timeline([special(604_000, 1, 2)]), {PA}) is None


# ── Données envoyées au service ─────────────────────────────
def test_donnees_du_clip() -> None:
    dragons = [
        {
            "type": "ELITE_MONSTER_KILL",
            "monsterType": "DRAGON",
            "monsterSubType": name,
            "timestamp": t,
            "killerId": 1,
        }
        for name, t in (("FIRE_DRAGON", 300_000), ("ELDER_DRAGON", 400_000), ("AIR_DRAGON", 700_000))
    ]
    towers = [
        {
            "type": "BUILDING_KILL",
            "buildingType": kind,
            "position": {"x": x, "y": 4505},
            "teamId": 200,
            "timestamp": t,
            "killerId": 1,
        }
        for kind, x, t in (
            ("TOWER_BUILDING", 13866, 300_000),
            ("INHIBITOR_BUILDING", 13604, 400_000),
            ("TOWER_BUILDING", 8955, 900_000),
        )
    ]
    events = copy.deepcopy(TRIPLE) + dragons + towers
    events[2]["victimDamageReceived"].append(damage(0, "", 0, 80))
    timeline = make_timeline(events)
    multi = best_multi_kill(timeline, {PA})
    job = build_job(Match.from_api(make_clip_match()), timeline, multi, LABELS)

    assert (job["hero"], job["sequence"], job["labels"]) == (1, [1, 2, 3], LABELS)
    assert job["dragons"] == ["FIRE_DRAGON"]  # ni l'Ancestral, ni ceux d'après
    assert job["fallen"] == [  # pas la tourelle tombée après le clip
        {"t": 300.0, "x": 13866, "z": 4505, "inhibitor": False},
        {"t": 400.0, "x": 13604, "z": 4505, "inhibitor": True},
    ]
    assert job["players"]["1"]["champ"] == "Ahri"
    assert (job["players"]["1"]["hp"], job["players"]["1"]["lvl"]) == (2100, 11)
    assert job["players"]["1"]["frames"][0] == [540.0, 1000, 2000]

    before, first, second, _ = job["kills"]
    assert before["received"] == before["dealt"] == []
    assert first["g"] == 400 and first["t"] == 600.0 and "hx" not in first
    assert (second["hx"], second["hz"]) == (4900, 5900)
    assert second["received"][0]["p"] == 1 and second["received"][0]["ma"] == 300
    assert second["received"][1]["name"] == "sru_dragon_fire"  # un monstre : son nom, pas un sort
    assert second["dealt"][0]["target"] == 1


# ── Service ─────────────────────────────────────────────────
@pytest.fixture
async def service():
    """Vrai serveur HTTP local, dont chaque test choisit la réponse."""
    state = {"status": 200, "body": b"mp4"}

    async def render(request: web.Request) -> web.Response:
        state["job"] = await request.json()
        return web.Response(status=state["status"], body=state["body"])

    app = web.Application()
    app.router.add_post("/render", render)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    client = ClipService(f"http://127.0.0.1:{port}/")
    yield client, state
    await client.close()
    await runner.cleanup()


async def test_service(service, monkeypatch) -> None:
    client, state = service
    assert client.enabled and not ClipService("").enabled and not ClipService(None).enabled
    assert await client.render({"hero": 1}) == b"mp4"
    assert state["job"] == {"hero": 1}

    monkeypatch.setattr(clips, "MAX_VIDEO_BYTES", 2)
    with pytest.raises(ClipError, match="trop lourde"):
        await client.render({})
    state.update(status=500, body=b"champion inconnu")
    with pytest.raises(ClipError, match="champion inconnu"):
        await client.render({})


async def test_service_injoignable() -> None:
    client = ClipService("http://127.0.0.1:9")
    with pytest.raises(ClipError, match="injoignable"):
        await client.render({})
    await client.close()


# ── Alerte ──────────────────────────────────────────────────
class FakeClips:
    enabled = True

    def __init__(self) -> None:
        self.jobs: list[dict] = []
        self.error: Exception | None = None
        self.gate: asyncio.Event | None = None

    async def render(self, job: dict) -> bytes:
        self.jobs.append(job)
        if self.gate:
            await self.gate.wait()
        if self.error:
            raise self.error
        return b"mp4"

    async def close(self) -> None: ...


@pytest.fixture
def filmed(tracked_bot, tracking, riot, monkeypatch) -> FakeClips:
    """Alice vient de finir une partie avec un triple."""
    monkeypatch.setitem(MATCHES, "EUW1_900", make_clip_match())
    riot.timelines["EUW1_900"] = make_timeline(TRIPLE)
    tracked_bot.clips = FakeClips()
    return tracked_bot.clips


async def play(tracking, riot) -> None:
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_900", "EUW1_100"]
    await tracking.run_cycle()


async def wait_clips(tracking) -> None:
    await asyncio.gather(*tracking._clips)


async def test_clip_en_reponse_a_l_alerte(filmed, tracking, riot, channel) -> None:
    filmed.gate = asyncio.Event()
    await play(tracking, riot)
    # L'alerte n'attend pas le rendu.
    before = len(channel.sent)
    assert before >= 1 and not any("clip.mp4" in files_of(m) for m in channel.sent)

    filmed.gate.set()
    await wait_clips(tracking)
    clip = channel.sent[-1]
    assert len(channel.sent) == before + 1
    assert clip["content"] == "🎬 Triple de **Alice#EUW**. Action reconstituée."
    assert files_of(clip) == ["clip.mp4"]
    assert clip["reference"].message_id == channel.id * 1000 + 1
    assert filmed.jobs[0]["labels"] == {
        "player": "Alice",
        "score": "{kills} kills · {deaths} morts",
        "note": "reconstitution",
    }
    assert riot.calls["timeline"] == 1


@pytest.mark.parametrize("reason", ["reglage", "service", "double"])
async def test_pas_de_clip(filmed, tracking, riot, db, channel, monkeypatch, reason) -> None:
    if reason == "reglage":
        db.set_option(GUILD_ID, "clips", False)
    elif reason == "service":
        filmed.enabled = False
    else:
        monkeypatch.setitem(MATCHES, "EUW1_900", make_clip_match(multi=2))
    await play(tracking, riot)
    await wait_clips(tracking)
    assert channel.sent and filmed.jobs == []
    assert riot.calls["timeline"] == 0  # pas de requête Riot pour rien


@pytest.mark.parametrize("error", [ClipError("rendu trop long"), RuntimeError("bug")])
async def test_echec_du_clip_journalise(filmed, tracking, riot, channel, caplog, error) -> None:
    filmed.error = error
    with caplog.at_level(logging.ERROR, "botdiff.tracking"):
        await play(tracking, riot)
        await wait_clips(tracking)
    assert channel.sent and not any("clip.mp4" in files_of(m) for m in channel.sent)
    assert "EUW1_900" in caplog.text


async def test_trop_de_clips_en_attente(filmed, tracking, riot, monkeypatch) -> None:
    monkeypatch.setattr("cogs.tracking.MAX_PENDING_CLIPS", 0)
    await play(tracking, riot)
    assert not tracking._clips and filmed.jobs == []
