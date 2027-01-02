"""/setup_panel : panneau du serveur, modifié à chaque cycle."""

from __future__ import annotations

import asyncio
import types
from datetime import datetime
from unittest.mock import Mock

import discord
import pytest
from discord import app_commands

from embeds.panel import MAX_LIVE, MAX_RANKED, build_panel_embeds
from emojis import Emojis
from leaderboard import TIMEZONE
from models import LiveGame
from riot_api import RiotAPIError

from .conftest import (
    CHANNEL_2,
    CHANNEL_ID,
    GUILD_ID,
    PA,
    PB,
    FakeInteraction,
    invoke,
    make_live_game,
)

AHRI, WUKONG = 103, 62
NOW = int(datetime(2027, 1, 2, 21, 0, tzinfo=TIMEZONE).timestamp())
STARTED = 1_700_000_000  # make_live_game
REMOVE = app_commands.Choice(name="Remove the panel", value="remove")


def texts(message: dict) -> tuple[str, str]:
    live, ranking = message["embeds"]
    return live.description, ranking.description


def last_edit(channel) -> tuple[str, str]:
    return texts(channel.edited[-1][1])


async def panel(bot, cmds, **options) -> FakeInteraction:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.setup_panel, it, options.get("channel"), options.get("action"))
    return it


def chosen(channel, **perms: bool):
    """Le salon tel que Discord le donne à la commande."""
    permissions = discord.Permissions.all()
    permissions.update(**perms)
    return types.SimpleNamespace(
        id=channel.id, guild=types.SimpleNamespace(me=None), permissions_for=lambda _: permissions
    )


async def test_poste_puis_modifie_le_meme_message(tracked_bot, cmds, tracking, riot, db, channel) -> None:
    db.update_rank(PA, GUILD_ID, "GOLD", "II", 40)
    db.update_rank(PB, GUILD_ID, "PLATINUM", "IV", 10)
    it = await panel(tracked_bot, cmds)
    assert it.sent[0]["content"] == f"✅ Panneau posté dans <#{CHANNEL_ID}>. Il se met à jour tout seul."
    (message,) = channel.sent
    live, ranking = texts(message)
    assert live == "-# Il manque peut-être des games."  # aucun cycle depuis le démarrage
    assert ranking.split("\n")[:2] == [
        "🥇 <:rank_platinum:1> **Bob** · Platine IV · 10 LP",
        "🥈 <:rank_gold:2> **Alice** · Or II · 40 LP",
    ]

    await tracking.run_cycle(NOW)
    assert last_edit(channel)[0] == "Personne en game."
    db.set_option(GUILD_ID, "live_alerts", False)  # le panneau n'en dépend pas
    riot.live_games[PA] = make_live_game(900, [(PA, AHRI, 100)])
    await tracking.run_cycle(NOW + 120)

    assert len(channel.sent) == 1
    assert [message_id for message_id, _ in channel.edited] == [db.get_panel(GUILD_ID)[1]] * 2
    live, ranking = last_edit(channel)
    assert live == f"<:Ahri:4> **Alice** · Ahri · Classée Solo/Duo · <t:{STARTED}:R>"
    assert ranking.endswith(f"-# Mis à jour <t:{NOW + 120}:R>")


async def test_aucune_requete_riot_en_plus(tracked_bot, cmds, tracking, riot) -> None:
    riot.live_games[PA] = make_live_game(900, [(PA, AHRI, 100)])
    await tracking.run_cycle(NOW)
    riot.calls.clear()
    await tracking.run_cycle(NOW + 120)
    without = riot.calls.copy()

    riot.calls.clear()
    await panel(tracked_bot, cmds)
    assert not riot.calls
    await tracking.run_cycle(NOW + 240)
    assert riot.calls == without


async def test_lp_du_jour(tracked_bot, tracking, db, channel) -> None:
    db.update_rank(PA, GUILD_ID, "GOLD", "II", 40)
    db.update_rank(PB, GUILD_ID, "GOLD", "II", 30)
    await tracking.run_cycle(NOW)
    yesterday = NOW - 24 * 3600
    for match_id, ended_at, lp in (("A", NOW - 900, 21), ("B", NOW - 600, -39), ("C", yesterday, 100)):
        db.record_match_result(PA, GUILD_ID, match_id, lp > 0, ended_at, lp_delta=lp, queue_id=420)
    await tracked_bot.panels.post(GUILD_ID, channel, NOW)
    alice, bob = texts(channel.sent[-1])[1].split("\n")[:2]
    assert alice.endswith(" · 📉 **−18 LP** aujourd'hui")
    assert "aujourd'hui" not in bob


async def test_message_supprime_reposte(tracked_bot, cmds, tracking, db, channel) -> None:
    await panel(tracked_bot, cmds)
    old = db.get_panel(GUILD_ID)
    channel.deleted.add(old[1])
    await tracking.run_cycle(NOW)
    new = db.get_panel(GUILD_ID)
    assert len(channel.sent) == 2 and new != old
    await tracking.run_cycle(NOW + 120)
    assert len(channel.sent) == 2
    assert channel.edited[-1][0] == new[1]


async def test_panne_de_discord_ne_reposte_pas(tracked_bot, cmds, tracking, channel, caplog) -> None:
    await panel(tracked_bot, cmds)
    channel.edit_error = discord.HTTPException(types.SimpleNamespace(status=500, reason="boom"), "boom")
    await tracking.run_cycle(NOW)
    await tracking.run_cycle(NOW + 120)
    assert len(channel.sent) == 1
    assert len([r for r in caplog.records if "pas à jour" in r.message]) == 1  # pas une ligne par cycle

    channel.edit_error = None
    await tracking.run_cycle(NOW + 240)
    assert len(channel.edited) == 1


async def test_modification_trop_longue_abandonnee(
    tracked_bot, cmds, tracking, channel, monkeypatch, caplog
) -> None:
    await panel(tracked_bot, cmds)
    monkeypatch.setattr("panel.EDIT_TIMEOUT_S", 0.01)

    async def stuck(self, **_) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr("tests.conftest.FakeMessage.edit", stuck)
    await tracking.run_cycle(NOW)
    assert "délai dépassé" in caplog.text and len(channel.sent) == 1


async def test_deplacer_le_panneau(tracked_bot, cmds, tracking, db, channel, channel_2) -> None:
    await panel(tracked_bot, cmds)
    old = db.get_panel(GUILD_ID)
    await panel(tracked_bot, cmds, channel=chosen(channel_2))
    assert channel.deleted == {old[1]}
    assert db.get_panel(GUILD_ID)[0] == CHANNEL_2
    await tracking.run_cycle(NOW)
    assert channel.edited == [] and len(channel_2.edited) == 1


async def test_retirer_le_panneau(tracked_bot, cmds, tracking, db, channel) -> None:
    it = await panel(tracked_bot, cmds, action=REMOVE)
    assert it.sent[0]["content"] == "❌ Pas de panneau sur ce serveur."
    await panel(tracked_bot, cmds)
    _, message_id = db.get_panel(GUILD_ID)
    it = await panel(tracked_bot, cmds, action=REMOVE)
    assert it.sent[0]["content"] == "✅ Panneau retiré."
    assert channel.deleted == {message_id} and db.get_panel(GUILD_ID) is None
    await tracking.run_cycle(NOW)
    assert len(channel.sent) == 1 and channel.edited == []


async def test_retire_pendant_un_cycle_pas_reposte(tracked_bot, cmds, db, channel, monkeypatch) -> None:
    await panel(tracked_bot, cmds)

    async def removed_meanwhile(self, **_) -> None:
        db.delete_panel(GUILD_ID)
        raise discord.NotFound(types.SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")

    monkeypatch.setattr("tests.conftest.FakeMessage.edit", removed_meanwhile)
    await tracked_bot.panels.update_all({}, NOW)
    assert len(channel.sent) == 1 and db.get_panel(GUILD_ID) is None


async def test_retire_pendant_le_nouvel_envoi(tracked_bot, cmds, db, channel, monkeypatch) -> None:
    await panel(tracked_bot, cmds)
    channel.deleted.add(db.get_panel(GUILD_ID)[1])
    send = channel.send

    async def slow_send(**message):
        db.delete_panel(GUILD_ID)
        return await send(**message)

    monkeypatch.setattr(channel, "send", slow_send)
    await tracked_bot.panels.update_all({}, NOW)
    assert db.get_panel(GUILD_ID) is None
    assert len(channel.sent) == 2 and len(channel.deleted) == 2  # le message en trop est supprimé


async def test_deux_commandes_en_meme_temps_un_seul_panneau(tracked_bot, cmds, db, channel) -> None:
    send = channel.send

    async def slow_send(**message):
        await asyncio.sleep(0)
        return await send(**message)

    channel.send = slow_send
    await asyncio.gather(panel(tracked_bot, cmds), panel(tracked_bot, cmds))
    assert len(channel.sent) == 2 and len(channel.deleted) == 1
    assert db.get_panel(GUILD_ID)[1] not in channel.deleted


async def test_message_du_panneau_pas_supprimable(tracked_bot, cmds, db, channel) -> None:
    await panel(tracked_bot, cmds)
    channel.edit_error = discord.Forbidden(types.SimpleNamespace(status=403, reason="Forbidden"), "no")
    it = await panel(tracked_bot, cmds, action=REMOVE)
    assert "à toi de le faire" in it.sent[0]["content"]
    assert db.get_panel(GUILD_ID) is None


async def test_refus(bot, cmds, db, channel, channel_2, monkeypatch) -> None:
    it = await panel(bot, cmds)
    assert it.sent[0]["content"] == "❌ Choisis d'abord le salon des alertes avec `/setup_channel`."
    db.set_channel(GUILD_ID, 999)  # salon supprimé depuis
    it = await panel(bot, cmds)
    assert it.sent[0]["content"] == "❌ Choisis d'abord le salon des alertes avec `/setup_channel`."
    db.set_channel(GUILD_ID, CHANNEL_ID)
    it = await panel(bot, cmds, channel=chosen(channel_2, send_messages=False))
    assert it.sent[0]["content"] == (
        f"❌ Je ne peux pas poster dans <#{CHANNEL_2}> : il me manque « Envoyer des messages »."
    )

    async def refused(*_, **__) -> None:
        raise discord.Forbidden(types.SimpleNamespace(status=403, reason="Forbidden"), "no")

    monkeypatch.setattr(channel, "send", refused)
    it = await panel(bot, cmds)
    assert it.sent[0]["content"] == f"❌ Impossible de poster dans <#{CHANNEL_ID}>."
    assert db.get_panel(GUILD_ID) is None and channel_2.sent == []


async def test_refuse_dans_un_fil(tracked_bot, cmds, db, monkeypatch) -> None:
    channels = {CHANNEL_ID: tracked_bot.get_channel(CHANNEL_ID), 77: Mock(spec=discord.Thread)}
    monkeypatch.setattr(tracked_bot, "get_channel", channels.get)
    it = FakeInteraction(tracked_bot)
    it.channel_id = 77
    await invoke(cmds, cmds.setup_panel, it)
    assert it.sent[0]["content"].startswith("❌ Pas de panneau dans un fil")
    assert db.get_panel(GUILD_ID) is None


async def test_spectator_en_panne(tracked_bot, cmds, tracking, riot, channel) -> None:
    await panel(tracked_bot, cmds)
    riot.live_games[PA] = make_live_game(900, [(PA, AHRI, 100)])
    riot.fail_live[PB] = RiotAPIError(503, "down")
    await tracking.run_cycle(NOW)
    lines = last_edit(channel)[0].split("\n")
    assert "**Alice**" in lines[0] and lines[1:] == ["-# Il manque peut-être des games."]


async def test_changement_de_cle_riot(tracked_bot, cmds, tracking, db, channel) -> None:
    await panel(tracked_bot, cmds)
    db.mark_all_stale()  # PUUID pas encore remplacés : on ne sait pas qui joue
    await tracking.run_cycle(NOW)
    assert last_edit(channel)[0] == "-# Il manque peut-être des games."
    for puuid in (PA, PB):  # introuvables : on n'en saura pas plus
        db.set_stale_reason(puuid, "introuvable")
    await tracking.run_cycle(NOW + 120)
    assert last_edit(channel)[0] == "Personne en game."


async def test_partie_deja_finie_pas_affichee(tracked_bot, cmds, tracking, riot, channel) -> None:
    """Spectator donne encore la partie dont l'alerte de fin vient de partir."""
    await panel(tracked_bot, cmds)
    await tracking.run_cycle(NOW)
    # La partie est trouvée dans l'historique de Bob, qui était avec Alice.
    riot.match_ids[PA] = riot.match_ids[PB] = ["EUW1_200", "EUW1_100"]
    riot.live_games[PA] = make_live_game(200, [(PA, AHRI, 100)])
    await tracking.run_cycle(NOW + 120)
    assert last_edit(channel)[0] == "Personne en game."


async def test_serveur_sans_joueur(tracked_bot, cmds, tracking, db, channel) -> None:
    await panel(tracked_bot, cmds)
    for name in ("Alice", "Bob"):
        db.remove_player(name, "EUW", GUILD_ID)
    await tracking.run_cycle(NOW)
    assert last_edit(channel)[1].startswith("Aucun joueur suivi.")


async def test_sans_salon_d_alerte_rien_ne_bouge(tracked_bot, cmds, tracking, db, channel_2) -> None:
    await panel(tracked_bot, cmds, channel=chosen(channel_2))
    db.set_channel(GUILD_ID, 999)  # salon supprimé : le serveur n'est plus suivi
    await tracking.run_cycle(NOW)
    assert channel_2.edited == []


@pytest.mark.parametrize("lang", ["fr", "en"])
async def test_ordre_et_limites(bot, db, lang) -> None:
    ranks = [("GOLD", "I", 99), ("CHALLENGER", "I", 900), ("MASTER", "I", 950), ("PLATINUM", "IV", 0)]
    for i, rank in enumerate(ranks):
        db.add_player(f"J{i}", "EUW", f"p{i}", GUILD_ID)
        db.update_rank(f"p{i}", GUILD_ID, *rank)
    db.add_player("Unranked", "EUW", "u", GUILD_ID)
    _, ranking = await build_panel_embeds(db.list_players(GUILD_ID), {}, {}, NOW, bot.icons, lang)
    lines = ranking.description.split("\n")
    assert [line.split("**")[1] for line in lines[:5]] == ["J2", "J1", "J3", "J0", "Unranked"]
    assert lines[3].startswith("4\\. ")
    assert lines[4] == f"5\\. **Unranked** · {'Non classé' if lang == 'fr' else 'Unranked'}"

    # Beaucoup de joueurs aux noms longs : toujours sous les limites de Discord.
    for i in range(60):
        db.add_player(f"Pseudo tres long{i:02}", "TAG42", f"q{i}", GUILD_ID)
        db.update_rank(f"q{i}", GUILD_ID, "GRANDMASTER", "I", 1000 + i)
    players = db.list_players(GUILD_ID)
    games = {
        p.puuid: LiveGame.from_api(make_live_game(n, [(p.puuid, WUKONG, 100)], queue=870))
        for n, p in enumerate(players, start=1)
    }
    lp = {p.puuid: -120 for p in players}
    embeds = await build_panel_embeds(players, games, lp, NOW, bot.icons, lang, True)
    id_digits = 18 * (MAX_LIVE + MAX_RANKED)  # ID des vrais emojis, bien plus longs que ceux des tests
    assert sum(len(e) for e in embeds) + id_digits <= 6000
    assert all(len(e.description) + id_digits <= 4096 for e in embeds)
    assert len(embeds[0].description.split("\n")) == MAX_LIVE + 2
    assert len(embeds[1].description.split("\n")) == MAX_RANKED + 2


# ── Icônes (emojis de l'application) ────────────────────────
async def test_chaque_icone_ajoutee_une_seule_fois(bot) -> None:
    icons = await bot.icons.load(["Ahri"], ["GOLD"])
    assert icons == {"Ahri": "<:Ahri:1>", "rank_gold": "<:rank_gold:2>"}
    assert all(image.startswith(b"\x89PNG") for image in bot.app_emojis.values())
    await bot.icons.load(["Ahri"], ["GOLD"])
    assert await Emojis(bot).load(["Ahri"], []) == icons  # après un redémarrage, relues chez Discord
    assert list(bot.app_emojis) == ["Ahri", "rank_gold"]


async def test_icone_refusee_texte_sans_icone(bot, db, monkeypatch) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.update_rank(PA, GUILD_ID, "GOLD", "II", 40)
    tries = []

    async def refused(*, name: str, image: bytes) -> None:
        tries.append(name)
        raise discord.HTTPException(types.SimpleNamespace(status=400, reason="Bad Request"), "full")

    monkeypatch.setattr(bot, "create_application_emoji", refused)
    for _ in range(2):
        embeds = await build_panel_embeds(db.list_players(GUILD_ID), {}, {}, NOW, bot.icons)
    assert embeds[1].description.startswith("🥇 **Alice** · Or II · 40 LP")
    assert tries == ["rank_gold"]  # pas redemandée à chaque cycle


async def test_panne_passagere_icone_redemandee(bot, monkeypatch) -> None:
    create = bot.create_application_emoji

    async def down(**_) -> None:
        raise discord.DiscordServerError(types.SimpleNamespace(status=503, reason="Unavailable"), "down")

    monkeypatch.setattr(bot, "create_application_emoji", down)
    assert await bot.icons.load(["Ahri"], []) == {}
    monkeypatch.setattr(bot, "create_application_emoji", create)
    assert await bot.icons.load(["Ahri"], []) == {}  # en pause
    bot.icons._paused_until = 0
    assert list(await bot.icons.load(["Ahri"], [])) == ["Ahri"]


async def test_emojis_trop_lents_n_arretent_pas_le_panneau(bot, monkeypatch) -> None:
    await bot.icons.load(["Ahri"], [])
    monkeypatch.setattr("emojis.TIMEOUT_S", 0.01)
    create = bot.create_application_emoji

    async def slow(**_) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(bot, "create_application_emoji", slow)
    assert list(await bot.icons.load(["Ahri", "MonkeyKing"], [])) == ["Ahri"]
    monkeypatch.setattr(bot, "create_application_emoji", create)
    monkeypatch.setattr("emojis.TIMEOUT_S", 20)
    # Pause : les panneaux suivants n'attendent pas à leur tour.
    assert list(await bot.icons.load(["MonkeyKing"], [])) == ["Ahri"]
    bot.icons._paused_until = 0
    assert list(await bot.icons.load(["MonkeyKing"], [])) == ["Ahri", "MonkeyKing"]
