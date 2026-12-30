"""Alertes envoyées au nom du joueur (webhook du salon)."""

from __future__ import annotations

import types

import discord
import pytest

from cogs.tracking import TrackingCog
from models import PlayerRef
from riot_api import RiotAPIError
from webhooks import sender_name

from .conftest import (
    CHANNEL_ID,
    GUILD_ID,
    PA,
    PB,
    FakeWebhook,
    files_of,
    make_live_game,
    texts_of,
    variants_of,
)

AHRI, WUKONG = 103, 62
ICON = "https://ddragon.leagueoflegends.com/cdn/99.1.1/img/profileicon/1.png"


@pytest.fixture
def hooked(channel):
    channel.manage_webhooks = True
    return channel


def http_error(kind: type[discord.HTTPException], status: int) -> discord.HTTPException:
    return kind(types.SimpleNamespace(status=status, reason="refusé"), "refusé")


async def _win(tracking, riot, db) -> None:
    """Alice gagne une classée et passe Platine IV."""
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.ranks[PA] = ("PLATINUM", "IV")
    await tracking.run_cycle()


async def test_fin_de_partie_et_rang_au_nom_du_joueur(tracked_bot, tracking, riot, hooked, db) -> None:
    await _win(tracking, riot, db)
    alert, tier_up = hooked.sent
    for message in (alert, tier_up):
        assert (message["username"], message["avatar_url"]) == ("Alice#EUW", ICON)
        assert message["allowed_mentions"].users is False
    # Le tag est déjà dans le nom de l'expéditeur.
    assert alert["content"] in variants_of("game_won_ranked", names="**Alice**")
    assert tier_up["content"] in variants_of("tier_up", name="**Alice**", old="Or I", new="Platine IV")
    assert len(hooked.hooks) == 1


async def test_membre_lie_cite_par_son_arobase(tracked_bot, tracking, riot, hooked, db) -> None:
    db.link_discord(PA, GUILD_ID, 42)
    await _win(tracking, riot, db)
    alert, tier_up = hooked.sent
    assert alert["content"] in variants_of("game_won_ranked", names="<@42>")
    assert tier_up["content"] in variants_of("tier_up", name="<@42>", old="Or I", new="Platine IV")


async def test_tilt_sans_notifier(tracked_bot, tracking, riot, hooked, db) -> None:
    db.link_discord(PB, GUILD_ID, 43)
    await tracking.run_cycle()
    db.update_streak(PB, GUILD_ID, -3)
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]
    await TrackingCog(tracked_bot).run_cycle()  # même après un redémarrage
    tilt = hooked.sent[-1]
    assert tilt["username"] == "Bob#EUW"
    assert tilt["content"] in variants_of("tilt_ranked", player="<@43>", count=4)
    assert tilt["allowed_mentions"].users is False


async def test_objectif_notifie_une_seule_fois(tracked_bot, tracking, riot, hooked, db) -> None:
    await tracking.run_cycle()
    db.link_discord(PA, GUILD_ID, 42)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", 1550, None, 0)
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.ranks[PA] = ("PLATINUM", "IV")
    await tracking.run_cycle()
    goal = hooked.sent[-1]
    assert goal["username"] == "Alice#EUW" and goal["allowed_mentions"].users is True
    assert goal["content"].count("<@42>") == 1 and "Alice" not in goal["content"]


async def test_plusieurs_joueurs_et_lien_vers_le_debut(tracked_bot, tracking, riot, hooked) -> None:
    await tracking.run_cycle()
    game = make_live_game(200, [(PA, AHRI, 100), (PB, WUKONG, 100)])
    riot.live_games = {PA: game, PB: game}
    await tracking.run_cycle()
    riot.live_games.clear()
    riot.match_ids = {PA: ["EUW1_200", "EUW1_100"], PB: ["EUW1_200", "EUW1_100"]}
    await tracking.run_cycle()

    start, end = hooked.sent[:2]
    assert start["username"] == end["username"] == "Alice#EUW & Bob#EUW"
    assert start["content"].split("\n")[0] in variants_of(
        "game_started_many_ranked", names="**Alice**, **Bob**"
    )
    url = f"https://discord.com/channels/{GUILD_ID}/{CHANNEL_ID}/{CHANNEL_ID * 1000 + 1}"
    assert texts_of(end)[0].endswith(f"\n-# [Début de la partie]({url})")


async def test_webhook_retrouve_apres_un_redemarrage(tracked_bot, tracking, riot, hooked, db) -> None:
    # Celui d'un autre bot et celui d'un membre ne sont pas à nous.
    hooked.hooks += [FakeWebhook(hooked, owner_id=7), FakeWebhook(hooked, token=None), FakeWebhook(hooked)]
    await _win(tracking, riot, db)
    assert len(hooked.hooks) == 3
    assert hooked.sent[0]["username"] == "Alice#EUW"


async def test_webhook_supprime(tracked_bot, tracking, riot, hooked, db) -> None:
    hook = FakeWebhook(hooked)
    hook.error = http_error(discord.NotFound, 404)
    hooked.hooks.append(hook)
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    await tracking.run_cycle()
    (alert,) = hooked.sent  # envoyée par le bot
    assert "username" not in alert and files_of(alert) == ["match_0.png"]

    hooked.hooks.clear()
    riot.match_ids[PA] = ["EUW1_301", "EUW1_200"]
    riot.match_ids[PB] = ["EUW1_301", "EUW1_100"]
    await tracking.run_cycle()
    assert hooked.sent[-1]["username"] == "Bob#EUW"  # webhook recréé
    assert len(hooked.hooks) == 1


async def test_panne_de_discord_sans_doublon(tracked_bot, tracking, riot, hooked, db) -> None:
    hook = FakeWebhook(hooked)
    hook.error = http_error(discord.DiscordServerError, 503)
    hooked.hooks.append(hook)
    await _win(tracking, riot, db)
    assert hooked.sent == []


async def test_creation_refusee(tracked_bot, tracking, riot, hooked, db, monkeypatch) -> None:
    async def refused(**_: object) -> None:
        raise http_error(discord.HTTPException, 400)  # trop de webhooks dans le salon

    monkeypatch.setattr(hooked, "create_webhook", refused)
    await _win(tracking, riot, db)
    assert "username" not in hooked.sent[0]
    assert hooked.sent[0]["content"] in variants_of("game_won_ranked", names="**Alice#EUW**")


async def test_icone_inconnue(tracked_bot, tracking, riot, hooked, db, monkeypatch) -> None:
    async def down(*_: object) -> None:
        raise RiotAPIError(503, "panne")

    monkeypatch.setattr(riot, "get_summoner_by_puuid", down)
    await _win(tracking, riot, db)
    assert hooked.sent[0]["username"] == "Alice#EUW" and "avatar_url" not in hooked.sent[0]


async def test_pseudo_refuse_par_discord(tracked_bot, hooked) -> None:
    senders = TrackingCog(tracked_bot).senders
    assert await senders.get(hooked, [PlayerRef("Discord Mod", "EUW", PA)]) is None


def test_nom_de_l_expediteur() -> None:
    def refs(count: int, name: str = "x" * 16) -> list[PlayerRef]:
        return [PlayerRef(name, "12345", str(i)) for i in range(count)]

    assert sender_name(refs(1, "Kaido")) == "Kaido#12345"
    assert sender_name(refs(4)) == " & ".join(["x" * 16] * 4)
    assert len(sender_name(refs(5))) == 80
