"""Tests des commandes slash."""

from __future__ import annotations

import discord
from discord import app_commands

from cogs.commands import CommandsCog
from riot_api import RiotAPIError

from .conftest import (
    GUILD_ID,
    PA,
    PB,
    FakeInteraction,
    button_labels,
    embeds_of,
    files_of,
    invoke,
    make_match,
    make_participant,
    variants_of,
)


async def test_add(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.add, it, "Alice", "EUW")
    assert it.deferred
    assert it.sent[0]["content"] == "✅ **Alice#EUW** est maintenant surveillé !"
    assert [p.puuid for p in db.list_players(GUILD_ID)] == [PA]


async def test_add_doublon(bot, cmds) -> None:
    await invoke(cmds, cmds.add, FakeInteraction(bot), "Alice", "EUW")
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.add, it, "Alice", "EUW")
    assert "déjà dans la liste" in it.sent[0]["content"]


async def test_add_joueur_inconnu_message_lisible(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.add, it, "Inconnu", "EUW")
    assert it.sent[0]["content"] == "❌ Joueur ou partie introuvable. Vérifie le pseudo et le tag."
    assert db.list_players(GUILD_ID) == []


async def test_cle_api_expiree(bot, cmds, riot, monkeypatch) -> None:
    async def forbidden(*_args):
        raise RiotAPIError(403, '{"status": {"message": "Forbidden"}}')

    monkeypatch.setattr(riot, "get_player", forbidden)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, it, "Alice", "EUW")
    assert it.sent[0]["content"] == "❌ La clé API Riot est invalide ou a expiré."


async def test_erreur_interne_sans_detail_technique(bot, cmds, riot, monkeypatch) -> None:
    async def crash(*_args):
        raise KeyError("summonerLevel")

    monkeypatch.setattr(riot, "get_summoner_by_puuid", crash)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, it, "Alice", "EUW")
    assert it.sent[0]["content"] == "❌ Une erreur interne est survenue."


async def test_erreur_avant_defer_est_ephemere(bot, cmds, db, monkeypatch) -> None:
    def crash(*_args):
        raise RuntimeError("db verrouillée")

    monkeypatch.setattr(db, "remove_player", crash)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.remove, it, "Alice", "EUW")
    assert it.sent[0]["ephemeral"] is True


async def test_remove(tracked_bot, cmds, db) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.remove, it, "bob", "euw")
    assert "retiré" in it.sent[0]["content"]
    assert [p.puuid for p in db.list_players(GUILD_ID)] == [PA]

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.remove, it, "Bob", "EUW")
    assert "n'est pas dans la liste" in it.sent[0]["content"]


async def test_autocompletion_remove(tracked_bot, cmds, db) -> None:
    db.add_player("Alice", "KR1", "puuid-A2", GUILD_ID)
    db.add_player("Charlie", "EUW", "puuid-C", GUILD_ID + 1)  # autre serveur

    choices = await cmds._riot_id_autocomplete(FakeInteraction(tracked_bot), "")
    assert [c.value for c in choices] == ["Alice", "Bob"]
    choices = await cmds._riot_id_autocomplete(FakeInteraction(tracked_bot), "bo")
    assert [c.value for c in choices] == ["Bob"]

    choices = await cmds._tag_autocomplete(FakeInteraction(tracked_bot, riot_id="alice"), "")
    assert [c.value for c in choices] == ["EUW", "KR1"]
    choices = await cmds._tag_autocomplete(FakeInteraction(tracked_bot, riot_id="Bob"), "")
    assert [c.value for c in choices] == ["EUW"]


def test_autocompletion_sur_remove_history_profile(cmds) -> None:
    for command in (cmds.remove, cmds.history, cmds.profile):
        params = {p.name: p for p in command.parameters}
        assert params["riot_id"].autocomplete and params["tag"].autocomplete, command.name
        assert params["riot_id"].required is (command is cmds.remove)  # vide : compte lié
        assert not params["tag"].required


async def test_tag_deduit_du_pseudo_suivi(tracked_bot, cmds, db) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.remove, it, "Bob")
    assert it.sent[0]["content"] == "🗑️ **Bob#EUW** a été retiré de la surveillance."
    assert [p.puuid for p in db.list_players(GUILD_ID)] == [PA]


async def test_tag_ambigu_ou_inconnu(tracked_bot, cmds, db) -> None:
    db.add_player("Alice", "KR1", "puuid-A2", GUILD_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.history, it, "Alice")
    assert it.sent[0]["content"] == (
        "❌ Plusieurs joueurs suivis s'appellent **Alice** (#EUW, #KR1) : précise le tag."
    )
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.profile, it, "Inconnu")
    assert it.sent[0]["content"] == "❌ **Inconnu** n'est pas suivi sur ce serveur : précise son tag."


async def test_list_vide(bot, cmds) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.list_players, it)
    assert it.sent[0]["content"] == "Aucun joueur suivi. Ajoute-en un avec `/add`."


async def test_list(tracked_bot, cmds) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.list_players, it)
    embed = it.sent[0]["embed"]
    assert embed.description == "**Alice#EUW**\n**Bob#EUW**"
    assert embed.footer.text == "2 joueurs"


async def test_setup_channel(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.setup_channel, it)
    assert db.get_channel(GUILD_ID) == it.channel_id
    assert "webhooks" not in it.sent[0]["content"]


async def test_setup_channel_sans_webhooks(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    it.app_permissions.update(manage_webhooks=False)
    await invoke(cmds, cmds.setup_channel, it)
    assert db.get_channel(GUILD_ID) == it.channel_id  # facultatif : le salon est quand même choisi
    assert "« Gérer les webhooks »" in it.sent[0]["content"]


async def test_setup_channel_refuses_channel_the_bot_cannot_see(bot, cmds, db) -> None:
    # Salon privé sans le rôle du bot : la réponse slash passerait, mais pas les alertes.
    it = FakeInteraction(bot)
    it.app_permissions = discord.Permissions(send_messages=True, embed_links=True, attach_files=True)
    await invoke(cmds, cmds.setup_channel, it)
    assert db.get_channel(GUILD_ID) is None
    (msg,) = it.sent
    assert msg["ephemeral"] is True
    assert "« Voir le salon »" in msg["content"]
    assert "Envoyer des messages" not in msg["content"]


async def test_history(bot, cmds, riot) -> None:
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.history, it, "Alice", "EUW")
    msg = it.sent[0]
    assert len(embeds_of(msg)) == 1  # un seul embed compact
    desc = embeds_of(msg)[0].description
    assert desc.count("\n-# ") == 2  # une ligne (+ sous-ligne) par partie
    assert "dégâts" not in desc
    assert files_of(msg) == ["history.png"]
    assert button_labels(msg) == ["DPM.LOL"]


async def test_history_sans_partie(bot, cmds, riot) -> None:
    riot.match_ids[PA] = []
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.history, it, "Alice", "EUW")
    assert it.sent[0]["content"] == "❌ Aucune partie récente trouvée pour **Alice#EUW**."


async def test_profile(bot, cmds, riot) -> None:
    riot.match_ids[PB] = ["EUW1_301", "EUW1_200"]
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, it, "Bob", "EUW")
    embed = embeds_of(it.sent[0])[0]
    assert embed.author.name == "Bob#EUW · niveau 321"
    assert [f.name for f in embed.fields] == [
        "Solo/Duo",
        "Flex",
        "2 dernières parties",
    ]
    assert embed.fields[0].value == "**Argent II · 50 LP**\n10V 8D · 56%"
    assert files_of(it.sent[0]) == ["profile.png"]


async def test_test_alert(bot, cmds, riot) -> None:
    riot.match_ids[PA] = ["EUW1_200"]
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it, "Alice", "EUW")
    msg = it.sent[0]
    assert msg["content"] in variants_of("game_won_ranked", names="**Alice#EUW**")
    assert button_labels(msg) == ["Profil", "Détails", "DPM.LOL"]


async def test_test_alert_cite_le_membre_lie(tracked_bot, cmds, riot, db) -> None:
    db.link_discord(PA, GUILD_ID, 42)
    riot.match_ids[PA] = ["EUW1_200"]
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.test_alert, it, "Alice", "EUW")
    assert it.sent[0]["content"] in variants_of("game_won_ranked", names="<@42>")


async def test_test_alert_recap_de_session(bot, cmds, riot, monkeypatch) -> None:
    """Dernière session d'après les parties Riot : l'ARAM et la vieille partie n'en font pas partie."""
    import tests.conftest as conftest

    end = 1_800_000_000_000  # millisecondes, comme chez Riot
    games = {
        "EUW1_501": (True, end - 5 * 3600_000, 420),  # plus de 2 h de pause avant la suivante : autre session
        "EUW1_502": (True, end - 70 * 60_000, 420),
        "EUW1_503": (True, end - 35 * 60_000, 450),  # ARAM : ignorée
        "EUW1_504": (False, end - 35 * 60_000, 440),
        "EUW1_505": (False, end, 420),
    }
    matches = dict(conftest.MATCHES)
    for match_id, (win, ended, queue) in games.items():
        data = make_match(match_id, [make_participant(PA, 100, win, "Yasuo")], queue=queue)
        data["info"]["gameEndTimestamp"] = ended
        matches[match_id] = data
    monkeypatch.setattr(conftest, "MATCHES", matches)
    riot.match_ids[PA] = sorted(games, reverse=True)

    it = FakeInteraction(bot)
    await invoke(
        cmds, cmds.test_alert, it, "Alice", "EUW", app_commands.Choice(name="Session recap", value="session")
    )
    embed = embeds_of(it.sent[0])[0]
    assert embed.title == "Session de Alice#EUW"
    assert embed.description.split("\n")[0] in variants_of(
        "session_bad_ranked", player="Alice#EUW", wins=1, losses=2
    )
    details = "\n".join(embed.description.split("\n")[1:])  # la phrase d'accroche peut citer les LP
    assert "✅❌❌" in details and "LP" not in details


def test_permissions() -> None:
    admin = discord.Permissions(manage_guild=True)
    commands = {c.name: c for c in CommandsCog.__cog_app_commands__}
    assert commands["setup_channel"].default_permissions == admin
    assert commands["test_alert"].default_permissions == admin
    for name in ("add", "remove", "list", "history", "profile"):
        assert commands[name].default_permissions is None, name
    assert commands["help"].default_permissions is None
    # /help marche aussi en message privé ; tout le reste a besoin d'un serveur.
    assert [name for name, c in commands.items() if not c.guild_only] == ["help"]
