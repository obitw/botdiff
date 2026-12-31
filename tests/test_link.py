"""Tests de la liaison entre comptes suivis et membres Discord (/add, son bouton, /unlink, /list)."""

from __future__ import annotations

import types

import discord
import pytest

from embeds.views import ClaimButton
from models import split_riot_id

from .conftest import (
    GUILD_2,
    GUILD_ID,
    OTHER_USER_ID,
    PA,
    PB,
    USER_ID,
    FakeInteraction,
    button_labels,
    buttons_of,
    embeds_of,
    invoke,
)


def member(user_id: int) -> types.SimpleNamespace:
    return types.SimpleNamespace(id=user_id, mention=f"<@{user_id}>")


def linked_id(db, puuid=PA, guild_id=GUILD_ID):
    return next(p.discord_id for p in db.list_players(guild_id) if p.puuid == puuid)


async def add(bot, cmds, *args, **kwargs) -> dict:
    it = FakeInteraction(bot, **kwargs)
    await invoke(cmds, cmds.add, it, *args)
    (reply,) = it.sent
    return reply


async def click(bot, reply: dict, user_id: int = USER_ID, **kwargs) -> FakeInteraction:
    """Clic sur « C'est mon compte », après un redémarrage : le bouton est refait depuis son custom_id."""
    (button,) = buttons_of(reply)
    custom_id = button.item.custom_id if hasattr(button, "item") else button.custom_id
    it = FakeInteraction(bot, user_id=user_id, **kwargs)
    match = ClaimButton.__discord_ui_compiled_template__.fullmatch(custom_id)
    await (await ClaimButton.from_custom_id(it, None, match)).callback(it)
    return it


# ── Bouton « C'est mon compte » ─────────────────────────────
async def test_add_puis_c_est_mon_compte(bot, cmds, db) -> None:
    reply = await add(bot, cmds, "Alice", "EUW")
    assert reply["content"] == "✅ **Alice#EUW** est maintenant surveillé !"
    assert button_labels(reply) == ["C'est mon compte"]
    assert linked_id(db) is None  # celui qui ajoute n'est pas lié à la place du joueur

    it = await click(bot, reply, OTHER_USER_ID)  # sans permission : c'est son compte
    assert linked_id(db) == OTHER_USER_ID
    (edited,) = it.edited
    assert edited["content"] == f"🔗 **Alice#EUW** est maintenant lié à <@{OTHER_USER_ID}>."
    assert edited["view"] is None  # le bouton disparaît
    assert edited["allowed_mentions"].users is False  # pas de notification


async def test_bouton_perime(bot, cmds, db) -> None:
    reply = await add(bot, cmds, "Alice", "EUW")
    db.link_discord(PA, GUILD_ID, OTHER_USER_ID)
    it = await click(bot, reply, manage_guild=True)  # même un gestionnaire ne prend pas le compte par erreur
    assert it.sent[0]["content"] == f"❌ **Alice#EUW** est déjà lié à <@{OTHER_USER_ID}>."
    assert it.sent[0]["ephemeral"] is True and it.edited == []
    assert linked_id(db) == OTHER_USER_ID

    db.remove_player("Alice", "EUW", GUILD_ID)
    it = await click(bot, reply)
    assert "n'est plus suivi" in it.sent[0]["content"] and it.sent[0]["ephemeral"] is True
    assert db.list_players(GUILD_ID) == []


async def test_refaire_add_pour_se_lier_plus_tard(tracked_bot, cmds, db) -> None:
    db.set_option(GUILD_ID, "managers_only", True)  # rien à ajouter : ouvert à tous
    tracked_bot.max_players = 1
    reply = await add(tracked_bot, cmds, "alice")
    assert reply["content"] == "👀 **Alice#EUW** est déjà suivi, mais lié à personne."
    await click(tracked_bot, reply)
    assert linked_id(db) == USER_ID

    reply = await add(tracked_bot, cmds, "alice")
    assert reply["content"] == f"👀 **Alice#EUW** est déjà suivi, et lié à <@{USER_ID}>."
    assert reply.get("view") is None and reply["allowed_mentions"].users is False
    assert len(db.list_players(GUILD_ID)) == 2


async def test_bouton_en_anglais(bot, cmds, db) -> None:
    db.set_language(GUILD_ID, "en")
    assert button_labels(await add(bot, cmds, "Alice", "EUW")) == ["That's my account"]


# ── /add avec un membre ─────────────────────────────────────
async def test_add_joueur_deja_suivi_avec_un_membre(tracked_bot, cmds, db) -> None:
    db.set_option(GUILD_ID, "managers_only", True)
    reply = await add(tracked_bot, cmds, "alice", None, member(USER_ID))
    assert reply["content"] == f"🔗 **Alice#EUW** est maintenant lié à <@{USER_ID}>."
    assert reply["allowed_mentions"].users is False and reply.get("view") is None
    assert linked_id(db) == USER_ID


async def test_lier_un_autre_membre_demande_gerer_le_serveur(tracked_bot, cmds, db) -> None:
    reply = await add(tracked_bot, cmds, "Alice", "EUW", member(OTHER_USER_ID))
    assert "Gérer le serveur" in reply["content"] and reply["ephemeral"] is True
    assert linked_id(db) is None

    await add(tracked_bot, cmds, "Alice", "EUW", member(OTHER_USER_ID), manage_guild=True)
    assert linked_id(db) == OTHER_USER_ID


async def test_compte_deja_lie_a_quelqu_un_d_autre(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, OTHER_USER_ID)
    reply = await add(tracked_bot, cmds, "Alice", None, member(USER_ID))
    assert reply["content"] == f"❌ **Alice#EUW** est déjà lié à <@{OTHER_USER_ID}>."
    assert linked_id(db) == OTHER_USER_ID

    # Un gestionnaire peut réattribuer le compte.
    await add(tracked_bot, cmds, "Alice", None, member(USER_ID), manage_guild=True)
    assert linked_id(db) == USER_ID


async def test_add_refuse(tracked_bot, cmds, db, riot) -> None:
    riot.accounts["puuid-C"] = ("Carol", "EUW")

    async def refused(*args) -> str:
        reply = await add(tracked_bot, cmds, *args)
        assert reply["ephemeral"] is True
        assert len(db.list_players(GUILD_ID)) == 2  # rien n'est ajouté
        return reply["content"]

    assert "précise son tag" in await refused("Carol")
    assert "à quelqu'un d'autre" in await refused("Carol", "EUW", member(OTHER_USER_ID))
    tracked_bot.max_players = 2
    assert "la limite est de 2" in await refused("Carol", "EUW", member(USER_ID))
    tracked_bot.max_players = 25
    db.set_option(GUILD_ID, "managers_only", True)
    assert "ajouter ou retirer un joueur" in await refused("Carol", "EUW", member(USER_ID))


async def test_compte_renomme_et_deja_lie(tracked_bot, cmds, db, riot) -> None:
    """Le nouveau pseudo n'est pas encore connu du bot, mais le compte est celui d'un autre membre."""
    db.link_discord(PA, GUILD_ID, OTHER_USER_ID)
    riot.accounts[PA] = ("NouveauNom", "EUW")
    reply = await add(tracked_bot, cmds, "NouveauNom", "EUW", member(USER_ID))
    assert "est déjà lié à" in reply["content"]
    assert linked_id(db) == OTHER_USER_ID


async def test_pseudo_repris_par_un_autre_compte(tracked_bot, cmds, db, riot) -> None:
    """« Alice » suivie a changé de pseudo, quelqu'un d'autre l'a pris : c'est un ajout, réservé ici."""
    db.set_option(GUILD_ID, "managers_only", True)
    riot.accounts[PA] = ("NouveauNom", "EUW")
    riot.accounts["puuid-C"] = ("Alice", "EUW")
    assert "ajouter ou retirer un joueur" in (await add(tracked_bot, cmds, "Alice", "EUW"))["content"]
    assert len(db.list_players(GUILD_ID)) == 2


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("Hide on bush#KR1", None), ("Hide on bush", "KR1")),
        ((" Faker # T1 ", ""), ("Faker", "T1")),
        (("Faker", "#T1"), ("Faker", "T1")),
        (("Faker#EUW", "T1"), ("Faker", "T1")),
        (("Faker#", None), ("Faker", None)),
        (("Faker", None), ("Faker", None)),
    ],
)
def test_split_riot_id(args, expected) -> None:
    assert split_riot_id(*args) == expected


async def test_riot_id_complet_dans_le_pseudo(bot, cmds, db) -> None:
    async def run(command, *args) -> dict:
        it = FakeInteraction(bot)
        await invoke(cmds, command, it, *args)
        return it.sent[0]

    assert (await run(cmds.add, "Alice#EUW"))["content"].startswith("✅ **Alice#EUW**")
    assert (await run(cmds.add, "Alice#EUW", None, member(USER_ID)))["content"].startswith("🔗 **Alice#EUW**")
    assert embeds_of(await run(cmds.history, "Alice#EUW"))
    assert embeds_of(await run(cmds.profile, "Alice#EUW"))
    assert embeds_of(await run(cmds.history, "Bob#EUW"))  # pas suivi : demandé à Riot
    assert (await run(cmds.unlink, "Alice#EUW"))["content"].startswith("✂️")
    assert (await run(cmds.remove, "Alice#EUW"))["content"].startswith("🗑️ **Alice#EUW**")
    assert db.list_players(GUILD_ID) == []


async def test_autocompletion_avec_un_riot_id_complet(tracked_bot, cmds) -> None:
    choices = await cmds._riot_id_autocomplete(FakeInteraction(tracked_bot), "alice#eu")
    assert [c.value for c in choices] == ["Alice"]
    choices = await cmds._tag_autocomplete(FakeInteraction(tracked_bot, riot_id="Alice#EUW"), "")
    assert [c.value for c in choices] == ["EUW"]


async def test_unlink(tracked_bot, cmds, db) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.unlink, it, "Alice", None)
    assert it.sent[0]["content"] == "❌ **Alice#EUW** n'est lié à aucun membre."

    db.link_discord(PA, GUILD_ID, OTHER_USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.unlink, it, "Alice", None)
    assert "seul ce membre" in it.sent[0]["content"]
    assert linked_id(db) == OTHER_USER_ID

    it = FakeInteraction(tracked_bot, user_id=OTHER_USER_ID)
    await invoke(cmds, cmds.unlink, it, "Alice", None)
    assert it.sent[0]["content"] == f"✂️ **Alice#EUW** n'est plus lié à <@{OTHER_USER_ID}>."
    assert linked_id(db) is None


async def test_add_avec_membre(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.add, it, "Alice", "EUW", member(USER_ID))
    assert it.sent[0]["content"] == f"✅ **Alice#EUW** est maintenant surveillé !\n🔗 Lié à <@{USER_ID}>."
    assert linked_id(db) == USER_ID


async def test_add_avec_un_autre_membre_sans_permission(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.add, it, "Alice", "EUW", member(OTHER_USER_ID))
    assert "Gérer le serveur" in it.sent[0]["content"]
    assert db.list_players(GUILD_ID) == []  # rien n'est ajouté


async def test_list_affiche_les_membres_lies(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.list_players, it)
    (embed,) = embeds_of(it.sent[0])
    assert embed.description == f"**Alice#EUW** · <@{USER_ID}>\n**Bob#EUW**"
    assert embed.footer.text == "2 joueurs"


def test_liaison_conservee_par_serveur(db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.link_discord(PA, GUILD_ID, USER_ID)
    assert db.find_player("alice", "euw", GUILD_ID).discord_id == USER_ID
    assert db.find_player("Alice", "EUW", GUILD_2).discord_id is None
    assert db.find_player("Bob", "EUW", GUILD_ID) is None


def test_autocompletion_sur_add_et_unlink(cmds) -> None:
    for command in (cmds.add, cmds.unlink):
        params = {p.name: p for p in command.parameters}
        assert params["riot_id"].autocomplete and params["tag"].autocomplete, command.name
    membre = {p.name: p for p in cmds.add.parameters}["membre"]
    assert membre.type is discord.AppCommandOptionType.user and not membre.required


# ── /profile et /history sans pseudo : compte lié ───────────
async def test_history_et_profile_sans_pseudo_utilisent_le_compte_lie(tracked_bot, cmds, db, riot) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]

    async def no_lookup(*_args):
        raise AssertionError("le compte lié ne doit pas être recherché chez Riot")

    riot.get_player = no_lookup

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.history, it, None, None)
    assert button_labels(it.sent[0]) == ["DPM.LOL"]

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.profile, it, None, None)
    assert embeds_of(it.sent[0])[0].author.name.startswith("Alice#EUW · ")


async def test_sans_pseudo_ni_compte_lie(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, OTHER_USER_ID)  # lié à quelqu'un d'autre
    for command in (cmds.history, cmds.profile):
        it = FakeInteraction(tracked_bot)
        await invoke(cmds, command, it, None, None)
        assert it.sent[0]["content"] == (
            "❌ Aucun compte n'est lié à toi sur ce serveur : précise un pseudo, ou lie ton compte : "
            "`/add` avec ton pseudo, puis « C'est mon compte »."
        )
        assert it.sent[0]["ephemeral"] is True


async def test_sans_pseudo_plusieurs_comptes_lies(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    db.link_discord(PB, GUILD_ID, USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.profile, it, None, None)
    assert it.sent[0]["content"] == (
        "❌ Plusieurs comptes sont liés à toi (**Alice#EUW**, **Bob#EUW**) : précise le pseudo."
    )


async def test_compte_lie_sur_un_autre_serveur_ignore(tracked_bot, cmds, db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.link_discord(PA, GUILD_2, USER_ID)
    it = FakeInteraction(tracked_bot)  # serveur 1
    await invoke(cmds, cmds.history, it, None, None)
    assert "Aucun compte n'est lié à toi" in it.sent[0]["content"]


def test_pseudo_facultatif_sur_history_et_profile(cmds) -> None:
    for command in (cmds.history, cmds.profile):
        params = {p.name: p for p in command.parameters}
        assert not params["riot_id"].required and not params["tag"].required, command.name
