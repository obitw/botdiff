"""Clips des triples, quadras et pentas : la scène est tirée de la timeline de Riot, puis filmée
par le service de clips (dossier `clip-renderer/`), qui renvoie une vidéo."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

import aiohttp

from models import Match

MIN_KILLS = 3  # à partir du triple
SUMMONERS_RIFT = "CLASSIC"  # seule carte que le service sait dessiner
# Le détail des dégâts n'est envoyé que pour les kills proches de l'action.
CONTEXT_SECONDS = 12
# Un rendu sans carte graphique prend plusieurs minutes, et ils passent un par un.
RENDER_TIMEOUT_SECONDS = 2 * 3600
# Taille acceptée par Discord sur un serveur sans boost.
MAX_VIDEO_BYTES = 10 * 1024 * 1024


class ClipError(Exception):
    """Clip impossible : service injoignable, rendu en échec ou vidéo trop lourde."""


@dataclass(frozen=True)
class MultiKill:
    hero: int  # participantId du joueur
    puuid: str
    kills: tuple[int, ...]  # horodatages (ms), du premier au dernier


def clip_candidates(match: Match, puuids: Collection[str]) -> list[str]:
    """Joueurs qui ont fait au moins un triple sur la Faille : inutile de demander la timeline sinon."""
    if match.game_mode != SUMMONERS_RIFT:
        return []
    return [p.puuid for p in match.participants if p.puuid in puuids and p.largest_multi_kill >= MIN_KILLS]


def _events(timeline: dict[str, Any]) -> list[dict[str, Any]]:
    return [event for frame in timeline["info"]["frames"] for event in frame.get("events", [])]


def best_multi_kill(timeline: dict[str, Any], puuids: Collection[str]) -> MultiKill | None:
    """Le plus gros multi-kill de ces joueurs ; à égalité, le dernier de la partie."""
    ids = {p["participantId"]: p["puuid"] for p in timeline["info"]["participants"]}
    events = _events(timeline)
    best: tuple[int, int, int] | None = None
    for event in events:
        if event["type"] != "CHAMPION_SPECIAL_KILL" or event.get("killType") != "KILL_MULTI":
            continue
        length, hero = event.get("multiKillLength", 0), event["killerId"]
        if length >= MIN_KILLS and ids.get(hero) in puuids:
            best = max(best or (0, 0, 0), (length, event["timestamp"], hero))
    if best is None:
        return None
    length, end, hero = best
    kills = [
        e["timestamp"]
        for e in events
        if e["type"] == "CHAMPION_KILL" and e["killerId"] == hero and e["timestamp"] <= end
    ]
    return MultiKill(hero, ids[hero], tuple(sorted(kills)[-length:]))


def _hit(damage: dict[str, Any]) -> dict[str, Any]:
    source = damage.get("participantId", 0)
    return {
        "p": source,
        # Un monstre n'a pas de sort : son nom suffit.
        "name": ((damage.get("spellName") if source else damage.get("name")) or "").lower(),
        "slot": damage.get("spellSlot", -1),
        "basic": bool(damage.get("basic")),
        "ph": damage.get("physicalDamage", 0),
        "ma": damage.get("magicDamage", 0),
        "tr": damage.get("trueDamage", 0),
    }


def build_job(
    match: Match, timeline: dict[str, Any], multi: MultiKill, labels: dict[str, str]
) -> dict[str, Any]:
    """Données envoyées au service : joueurs, kills, dégâts et positions autour du multi-kill (en secondes)."""
    events = _events(timeline)
    first, last = multi.kills[0] / 1000, multi.kills[-1] / 1000
    frames = [f for f in timeline["info"]["frames"] if f["timestamp"] / 1000 <= last + 60]

    players: dict[str, Any] = {}
    for info in timeline["info"]["participants"]:
        number = str(info["participantId"])
        participant = match.participant(info["puuid"])
        if participant is None:
            raise ClipError(f"joueur {number} absent de la partie")
        seen = [(f["timestamp"] / 1000, f["participantFrames"][number]) for f in frames]
        before = [frame for t, frame in seen if t <= first] or [seen[0][1]]
        players[number] = {
            "champ": participant.champion,
            "team": participant.team_id,
            "lvl": before[-1]["level"],
            "hp": before[-1]["championStats"]["healthMax"],
            "frames": [
                [t, frame["position"]["x"], frame["position"]["y"]]
                for t, frame in seen
                if t >= first - 90 and "position" in frame
            ],
        }

    # Position du joueur au moment de ses kills : donnée seulement à partir du deuxième.
    hero_at = {
        e["timestamp"]: e["position"]
        for e in events
        if e["type"] == "CHAMPION_SPECIAL_KILL"
        and e.get("killType") == "KILL_MULTI"
        and e["killerId"] == multi.hero
    }
    kills, sequence = [], []
    for event in sorted((e for e in events if e["type"] == "CHAMPION_KILL"), key=lambda e: e["timestamp"]):
        t = event["timestamp"] / 1000
        if t > last + CONTEXT_SECONDS:
            break
        detailed = t >= first - CONTEXT_SECONDS
        kill = {
            "t": t,
            "k": event["killerId"],
            "v": event["victimId"],
            "a": event.get("assistingParticipantIds", []),
            "x": event["position"]["x"],
            "z": event["position"]["y"],
            "g": event.get("bounty", 0) + event.get("shutdownBounty", 0),
            "received": [_hit(d) for d in event.get("victimDamageReceived", [])] if detailed else [],
            "dealt": [
                {**_hit(d), "target": d.get("participantId", 0)} for d in event.get("victimDamageDealt", [])
            ]
            if detailed
            else [],
        }
        if event["killerId"] == multi.hero and event["timestamp"] in multi.kills:
            sequence.append(len(kills))
            if position := hero_at.get(event["timestamp"]):
                kill |= {"hx": position["x"], "hz": position["y"]}
        kills.append(kill)

    return {
        "hero": multi.hero,
        "players": players,
        "kills": kills,
        "sequence": sequence,
        # La carte change selon l'élément du 3e dragon.
        "dragons": [
            e["monsterSubType"]
            for e in events
            if e["type"] == "ELITE_MONSTER_KILL"
            and e.get("monsterType") == "DRAGON"
            and e.get("monsterSubType") != "ELDER_DRAGON"
            and e["timestamp"] / 1000 <= first
        ],
        # Tourelles et inhibiteurs déjà tombés : les autres sont encore debout.
        "fallen": [
            {
                "t": e["timestamp"] / 1000,
                "x": e["position"]["x"],
                "z": e["position"]["y"],
                "inhibitor": e.get("buildingType") == "INHIBITOR_BUILDING",
            }
            for e in events
            if e["type"] == "BUILDING_KILL" and "position" in e and e["timestamp"] / 1000 <= last
        ],
        "labels": labels,
    }


class ClipService:
    """Client du service de clips. Sans adresse, les clips sont désactivés."""

    def __init__(self, url: str | None) -> None:
        self.url = (url or "").rstrip("/")
        self._session: aiohttp.ClientSession | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    async def render(self, job: dict[str, Any]) -> bytes:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=RENDER_TIMEOUT_SECONDS, connect=10)
            )
        try:
            async with self._session.post(f"{self.url}/render", json=job) as response:
                if response.status != 200:
                    raise ClipError((await response.text())[:300])
                video = await response.read()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise ClipError(f"service de clips injoignable : {exc or type(exc).__name__}") from exc
        if len(video) > MAX_VIDEO_BYTES:
            raise ClipError(f"vidéo trop lourde ({len(video) / 1e6:.1f} Mo)")
        return video

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
