"""Fixtures et faux objets partagés par les tests.

Aucun test ne touche au réseau : l'API Riot, Discord et Data Dragon sont simulés.
"""

from __future__ import annotations

import copy
import io
import os
import sys
import tempfile
import types
from collections import Counter
from pathlib import Path
from typing import Any

import discord
import pytest
from discord import app_commands
from PIL import Image

os.environ.setdefault("BOTDIFF_DATA_DIR", tempfile.mkdtemp(prefix="botdiff-tests-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import embeds.animation  # noqa: E402
import embeds.images  # noqa: E402
import embeds.utils  # noqa: E402
from bot import BotDiff  # noqa: E402
from cogs.commands import CommandsCog  # noqa: E402
from cogs.tracking import TrackingCog  # noqa: E402
from database import Database  # noqa: E402
from models import LiveGame, PlayerRef  # noqa: E402
from riot_api import RiotAPI, RiotAPIError  # noqa: E402

PA, PB = "puuid-A", "puuid-B"
GUILD_ID, GUILD_2, CHANNEL_ID, CHANNEL_2 = 1, 2, 10, 20
USER_ID, OTHER_USER_ID = 42, 43
BOT_USER_ID = 99


# ── Données de match (format brut de l'API Riot) ───────────
def make_participant(
    puuid: str,
    team: int,
    win: bool,
    champ: str = "Ahri",
    kills: int = 5,
    deaths: int = 2,
    assists: int = 7,
    damage: int = 20000,
) -> dict[str, Any]:
    return {
        "puuid": puuid,
        "teamId": team,
        "win": win,
        "championName": champ,
        "kills": kills,
        "deaths": deaths,
        "assists": assists,
        "totalDamageDealtToChampions": damage,
        "totalMinionsKilled": 150,
        "neutralMinionsKilled": 10,
        "visionScore": 20,
        "summoner1Id": 4,
        "summoner2Id": 14,
        "riotIdGameName": puuid,
        "item0": 3089,
        "item1": 3020,
        "item6": 3340,
    }


def make_match(
    match_id: str, participants: list[dict[str, Any]], duration: int = 1800, queue: int = 420
) -> dict[str, Any]:
    return {
        "metadata": {"matchId": match_id},
        "info": {"gameDuration": duration, "queueId": queue, "participants": participants},
    }


MATCHES: dict[str, dict[str, Any]] = {
    "EUW1_100": make_match(
        "EUW1_100", [make_participant(PA, 100, True), make_participant(PB, 200, False, "Zed")]
    ),
    # Premade A + B (même équipe), victoire.
    "EUW1_200": make_match(
        "EUW1_200",
        [
            make_participant(PA, 100, True),
            make_participant(PB, 100, True, "Lux"),
            make_participant("other", 200, False, "Garen", damage=9000),
        ],
    ),
    # Remake (< 4 min).
    "EUW1_250": make_match("EUW1_250", [make_participant(PB, 100, False, "Lux")], duration=200),
    "EUW1_300": make_match("EUW1_300", [make_participant(PB, 100, False, "Lux")]),
    "EUW1_301": make_match("EUW1_301", [make_participant(PB, 100, False, "Lux")]),
    # ARAM (ne doit pas déclencher de vérification du rang).
    "EUW1_400": make_match("EUW1_400", [make_participant(PA, 100, True)], queue=450),
    # ARAM perdue (ne compte pas dans les séries).
    "EUW1_402": make_match("EUW1_402", [make_participant(PA, 100, False)], queue=450),
    # Classée Flex gagnée.
    "EUW1_440": make_match("EUW1_440", [make_participant(PA, 100, True)], queue=440),
    # Arène : 2ᵉ place (Riot dit « win » pour le top 4).
    "EUW1_1700": make_match("EUW1_1700", [{**make_participant(PA, 100, True), "placement": 2}], queue=1700),
}


def make_live_game(
    game_id: int, players: list[tuple[str, int, int]], queue: int = 420, game_type: str = "MATCHED_GAME"
) -> dict[str, Any]:
    """Partie en cours au format Spectator-V5 ; players : (puuid, championId, teamId)."""
    return {
        "gameId": game_id,
        "gameQueueConfigId": queue,
        "gameType": game_type,
        "gameMode": "CLASSIC",
        "gameStartTime": 1_700_000_000_000,
        "participants": [
            {"puuid": puuid, "championId": champ, "teamId": team} for puuid, champ, team in players
        ],
    }


# ── Faux client Riot ────────────────────────────────────────
class FakeRiot(RiotAPI):
    """Remplace les appels HTTP ; get_match / get_recent_matches restent ceux du vrai client."""

    def __init__(self) -> None:
        super().__init__("fake-key", rate_limits=[])
        self.match_ids: dict[str, list[str]] = {PA: ["EUW1_100"], PB: ["EUW1_100"]}
        self.ranks: dict[str, tuple[str, str]] = {PA: ("GOLD", "I"), PB: ("SILVER", "II")}
        self.lps: dict[str, int] = {}
        self.flex_ranks: dict[str, tuple[str, str, int]] = {}  # puuid → (tier, division, LP) en Flex
        self.season_games: dict[str, int] = {}  # puuid → classées Solo/Duo de la saison (18 si absent)
        self.fail_match_ids: dict[str, Exception] = {}
        self.accounts = {PA: ("Alice", "EUW"), PB: ("Bob", "EUW")}
        self.calls: Counter[str] = Counter()
        self.live_games: dict[str, dict[str, Any]] = {}  # puuid → partie en cours (Spectator-V5)
        self.fail_live: dict[str, Exception] = {}
        self.platforms: dict[str, str] = {}  # puuid → serveur de jeu (euw1 si absent)
        self.platform_calls: list[tuple[str, str]] = []  # (appel, serveur ou région) : league, live, ids

    async def get_active_region(self, puuid: str):
        self.calls["active_region"] += 1
        return {"puuid": puuid, "game": "lol", "region": self.platforms.get(puuid, "euw1")}

    async def get_match_ids(
        self, puuid: str, count: int = 5, start: int = 0, queue: int | None = None, **_: Any
    ):
        self.calls["match_ids"] += 1
        self.platform_calls.append(("ids", await self.region_of(puuid)))
        if puuid in self.fail_match_ids:
            raise self.fail_match_ids[puuid]
        return list(self.match_ids.get(puuid, []))[:count]

    async def get_match_detail(self, match_id: str):
        self.calls["match_detail"] += 1
        if match_id not in MATCHES:
            raise RiotAPIError(404, "match not found")
        return copy.deepcopy(MATCHES[match_id])

    async def get_league_entries_by_puuid(self, platform: str, puuid: str):
        self.calls["league"] += 1
        self.platform_calls.append(("league", platform))
        tier, rank = self.ranks[puuid]
        entries = [
            {
                "queueType": "RANKED_SOLO_5x5",
                "tier": tier,
                "rank": rank,
                "leaguePoints": self.lps.get(puuid, 50),
                "wins": (games := self.season_games.get(puuid, 18)) - games * 4 // 9,
                "losses": games * 4 // 9,
            }
        ]
        if puuid in self.flex_ranks:
            flex_tier, flex_rank, flex_lp = self.flex_ranks[puuid]
            entries.append(
                {
                    "queueType": "RANKED_FLEX_SR",
                    "tier": flex_tier,
                    "rank": flex_rank,
                    "leaguePoints": flex_lp,
                    "wins": 5,
                    "losses": 5,
                }
            )
        return entries

    async def get_player(self, game_name: str, tag_line: str) -> PlayerRef:
        for puuid, (name, tag) in self.accounts.items():
            if name.lower() == game_name.lower():
                return PlayerRef(name, tag, puuid)
        raise RiotAPIError(404, "Data not found")

    async def get_account_by_puuid(self, puuid: str):
        if puuid not in self.accounts:
            raise RiotAPIError(404, "Data not found")
        name, tag = self.accounts[puuid]
        return {"puuid": puuid, "gameName": name, "tagLine": tag}

    async def get_summoner_by_puuid(self, platform: str, puuid: str):
        return {"summonerLevel": 321, "profileIconId": 1}

    async def get_active_game(self, platform: str, puuid: str) -> LiveGame | None:
        self.calls["live"] += 1
        self.platform_calls.append(("live", platform))
        if puuid in self.fail_live:
            raise self.fail_live[puuid]
        raw = self.live_games.get(puuid)
        return LiveGame.from_api(copy.deepcopy(raw)) if raw else None


# ── Faux objets Discord ─────────────────────────────────────
def _received(content: str | None, message: dict[str, Any]) -> dict[str, Any]:
    """Message enregistré, après les vérifications que ferait Discord sur ses composants.

    `content` : le texte du message, qu'il soit envoyé tel quel ou dans des composants.
    """
    if isinstance(view := message.get("view"), discord.ui.LayoutView):
        assert content is None and not message.get("embeds") and message.get("embed") is None
        shown = [item.media.url for item in _gallery_items(message)]
        assert shown == [f"attachment://{name}" for name in files_of(message)]
        assert view.to_components()
        content = "\n".join(texts_of(message)) or None
    return {**message, "content": content}


class FakeWebhook:
    """Webhook d'un salon : ses messages arrivent dans `channel.sent`, avec `username` et `avatar_url`."""

    def __init__(self, channel: FakeChannel, owner_id: int = BOT_USER_ID, token: str | None = "t") -> None:
        self.id = 500 + len(channel.hooks)
        self.channel = channel
        self.user = types.SimpleNamespace(id=owner_id)
        self.token = token
        self.error: Exception | None = None

    async def send(self, content: str | None = None, *, wait: bool = False, **kwargs: Any) -> Any:
        assert wait  # sinon Discord ne renvoie pas le message
        assert "reference" not in kwargs  # un webhook ne peut pas répondre à un message
        assert 1 <= len(kwargs["username"]) <= 80
        if self.error is not None:
            raise self.error
        return await self.channel.send(content, **kwargs)


class FakeMessage:
    """Message déjà envoyé, retrouvé par son ID (channel.get_partial_message)."""

    def __init__(self, channel: FakeChannel, message_id: int) -> None:
        self.channel, self.id = channel, message_id

    def _check(self) -> None:
        if self.channel.edit_error is not None:
            raise self.channel.edit_error
        if self.id in self.channel.deleted:
            raise discord.NotFound(types.SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")

    async def edit(self, **kwargs: Any) -> None:
        self._check()
        self.channel.edited.append((self.id, kwargs))

    async def delete(self) -> None:
        self._check()
        self.channel.deleted.add(self.id)


class FakeChannel:
    def __init__(self, channel_id: int = CHANNEL_ID) -> None:
        self.id = channel_id
        self.sent: list[dict[str, Any]] = []
        self.guild = types.SimpleNamespace(me=types.SimpleNamespace(id=BOT_USER_ID))
        self.manage_webhooks = False  # sans la permission, les alertes partent sous le nom du bot
        self.hooks: list[FakeWebhook] = []
        self.edited: list[tuple[int, dict[str, Any]]] = []  # (ID du message, nouveau contenu)
        self.deleted: set[int] = set()
        self.edit_error: Exception | None = None

    def get_partial_message(self, message_id: int) -> FakeMessage:
        return FakeMessage(self, message_id)

    def permissions_for(self, member: Any) -> discord.Permissions:
        return discord.Permissions(manage_webhooks=self.manage_webhooks)

    async def webhooks(self) -> list[FakeWebhook]:
        return list(self.hooks)

    async def create_webhook(self, *, name: str) -> FakeWebhook:
        self.hooks.append(FakeWebhook(self))
        return self.hooks[-1]

    async def send(self, content: str | None = None, **kwargs: Any) -> Any:
        self.sent.append(_received(content, kwargs))
        return types.SimpleNamespace(id=self.id * 1000 + len(self.sent))


class FakeInteraction:
    def __init__(
        self,
        client: Any,
        guild_id: int | None = GUILD_ID,
        user_id: int = USER_ID,
        manage_guild: bool = False,
        locale: discord.Locale = discord.Locale.french,
        **namespace: Any,
    ) -> None:
        self.client = client
        self.locale = locale
        self.guild_id = guild_id
        self.guild = types.SimpleNamespace(id=guild_id) if guild_id is not None else None
        self.channel_id = CHANNEL_ID
        self.user = types.SimpleNamespace(id=user_id, mention=f"<@{user_id}>")
        self.permissions = types.SimpleNamespace(manage_guild=manage_guild)
        self.app_permissions = discord.Permissions.all()
        self.command = None
        self.namespace = types.SimpleNamespace(**namespace)
        self.deferred = False
        self.sent: list[dict[str, Any]] = []
        self.edited: list[Any] = []
        self.edit_error: Exception | None = None
        it = self

        class _Response:
            def is_done(self) -> bool:
                return it.deferred or bool(it.sent)

            async def defer(self, thinking: bool = False, **_: Any) -> None:
                it.deferred = True

            async def send_message(self, content: str | None = None, **kwargs: Any) -> None:
                it.sent.append(_received(content, kwargs))

            async def edit_message(self, view: Any, content: str | None = None, **kwargs: Any) -> None:
                if it.edit_error is not None:
                    raise it.edit_error
                assert view is None or view.to_components()
                it.edited.append(view if content is None else {"content": content, "view": view, **kwargs})
                it.deferred = True

        class _Followup:
            async def send(self, content: str | None = None, **kwargs: Any) -> None:
                it.sent.append(_received(content, kwargs))

        self.response = _Response()
        self.followup = _Followup()


def variants_of(key: str, lang: str = "fr", **params: Any) -> set[str]:
    """Toutes les formulations possibles d'un message à variantes (voir i18n.MESSAGE_VARIANTS)."""
    from i18n import variant, variant_count

    return {variant(lang, key, index, **params) for index in range(variant_count(lang, key))}


# Image d'une carte → (image, version texte de la carte) : voir no_network.
_TEXTS: dict[int, tuple[Any, Any]] = {}


def embeds_of(message: dict[str, Any]) -> list[Any]:
    """Cartes du message, en version texte : c'est le contenu de l'image."""
    if isinstance(message.get("view"), discord.ui.LayoutView):
        return [_TEXTS[id(file)][1] for file in message["files"]]
    if message.get("embeds"):
        return list(message["embeds"])
    if message.get("embed") is not None:
        return [message["embed"]]
    return []


def card_text(file: discord.File) -> str:
    """Version texte de la carte dessinée dans ce fichier."""
    return _TEXTS[id(file)][1].description


def files_of(message: dict[str, Any]) -> list[str]:
    files = message.get("files") or ([message["file"]] if message.get("file") else [])
    return [f.filename for f in files]


def _items(message: dict[str, Any], kind: type) -> list[Any]:
    view = message.get("view")
    return [item for item in view.walk_children() if isinstance(item, kind)] if view else []


def _gallery_items(message: dict[str, Any]) -> list[Any]:
    return [item for gallery in _items(message, discord.ui.MediaGallery) for item in gallery.items]


def texts_of(message: dict[str, Any]) -> list[str]:
    """Textes affichés autour des images, dans l'ordre."""
    return [text.content for text in _items(message, discord.ui.TextDisplay)]


def buttons_of(message: dict[str, Any]) -> list[Any]:
    return _items(message, (discord.ui.Button, discord.ui.DynamicItem))


def button_labels(message: dict[str, Any]) -> list[str]:
    return [getattr(button, "item", button).label for button in buttons_of(message)]


async def invoke(cog: Any, command: app_commands.Command, interaction: FakeInteraction, *args: Any) -> None:
    """Appelle une commande slash comme discord.py (erreurs → cog_app_command_error)."""
    try:
        await command.callback(cog, interaction, *args)
    except Exception as exc:
        await cog.cog_app_command_error(interaction, app_commands.CommandInvokeError(command, exc))


# ── Fixtures ────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Images et version Data Dragon factices, sans cache disque d'images."""
    monkeypatch.setattr(embeds.images, "_disk_dir", None)

    async def fake_download(url: str) -> Image.Image:
        return Image.new("RGBA", (64, 64), (200, 50, 50, 255))

    async def fake_version() -> str:
        return "99.1.1"

    async def fake_champions() -> dict[int, embeds.utils.Champion]:
        return {103: embeds.utils.Champion("Ahri", "Ahri"), 62: embeds.utils.Champion("MonkeyKing", "Wukong")}

    monkeypatch.setattr(embeds.images, "download_image", fake_download)

    illustrate = embeds.draw.illustrate

    async def recorded(embed: Any, *args: Any) -> Any:
        card, files = await illustrate(embed, *args)
        assert files, "carte non dessinée"  # sinon la version texte de secours cacherait une erreur
        _TEXTS[id(files[0])] = (files[0], embed)
        return card, files

    # Une animation demande des secondes de calcul : ici, seulement la première image et l'état final.
    def still(frame: Any, end: int, **_: Any) -> io.BytesIO:
        buf = io.BytesIO()
        frame(end).save(buf, "WEBP", save_all=True, append_images=[frame(0)])
        buf.seek(0)
        return buf

    monkeypatch.setattr(embeds.animation, "play", still)
    _TEXTS.clear()
    monkeypatch.setattr(embeds.draw, "illustrate", recorded)
    monkeypatch.setattr(embeds.utils, "get_ddragon_version", fake_version)
    monkeypatch.setattr(embeds.utils, "get_champions", fake_champions)


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture
def riot() -> FakeRiot:
    return FakeRiot()


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel(CHANNEL_ID)


@pytest.fixture
def channel_2() -> FakeChannel:
    return FakeChannel(CHANNEL_2)


@pytest.fixture
def bot(riot: FakeRiot, db: Database, channel: FakeChannel, channel_2: FakeChannel) -> BotDiff:
    b = BotDiff(riot_api=riot, db=db)
    channels = {CHANNEL_ID: channel, CHANNEL_2: channel_2}
    b.get_channel = channels.get  # type: ignore[method-assign]
    b.app_emojis = {}  # emojis de l'application : nom → image

    async def fetch_application_emojis() -> list[discord.PartialEmoji]:
        return [discord.PartialEmoji(name=name, id=i) for i, name in enumerate(b.app_emojis, start=1)]

    async def create_application_emoji(*, name: str, image: bytes) -> discord.PartialEmoji:
        assert 2 <= len(name) <= 32 and name not in b.app_emojis and len(image) <= 256 * 1024
        b.app_emojis[name] = image
        return discord.PartialEmoji(name=name, id=len(b.app_emojis))

    b.fetch_application_emojis = fetch_application_emojis  # type: ignore[method-assign]
    b.create_application_emoji = create_application_emoji  # type: ignore[method-assign]
    return b


@pytest.fixture
def tracked_bot(bot: BotDiff, db: Database) -> BotDiff:
    """Alice et Bob suivis sur le serveur 1, salon d'alerte configuré."""
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.add_player("Bob", "EUW", PB, GUILD_ID)
    db.set_channel(GUILD_ID, CHANNEL_ID)
    return bot


@pytest.fixture
def tracking(bot: BotDiff, monkeypatch: pytest.MonkeyPatch) -> TrackingCog:
    # Historique demandé à chaque cycle, comme si une partie venait de finir : les tests enchaînent
    # des cycles sans passer par Spectator. Le saut des joueurs inactifs a ses propres tests.
    monkeypatch.setattr("cogs.tracking.IDLE_RECHECK_SECONDS", 0)
    return TrackingCog(bot)


@pytest.fixture
def cmds(bot: BotDiff) -> CommandsCog:
    return CommandsCog(bot)
