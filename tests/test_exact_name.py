"""Pseudos affichés avec le nom exact donné par Riot, pas celui tapé (« rebeu2konoha#har »)."""

from __future__ import annotations

import types

import pytest

from models import PlayerRef, name_key

from .conftest import GUILD_2, GUILD_ID, PA, USER_ID, FakeInteraction, embeds_of, invoke
from .test_prefix import member, prefix, send  # noqa: F401  (fixture)

EXACT = ("Rebeu2Konoha", "HAR")


@pytest.fixture(autouse=True)
def account(riot) -> None:
    riot.accounts[PA] = EXACT


def names(db, guild_id: int = GUILD_ID) -> list[str]:
    return [p.ref.display for p in db.list_players(guild_id)]


async def add(bot, cmds, riot_id: str, tag: str, *args) -> str:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.add, it, riot_id, tag, *args)
    return it.sent[0]["content"]


def test_meme_nom_a_la_casse_et_aux_espaces_pres() -> None:
    exact = PlayerRef("Hide on bush", "KR1", "p")
    assert exact.same_name(PlayerRef("hideonbush", "kr1", "p"))
    assert not exact.same_name(PlayerRef("Hide on bush", "KR2", "p"))


async def test_add_enregistre_et_affiche_le_nom_exact(bot, cmds, db) -> None:
    assert await add(bot, cmds, "rebeu2konoha", "har") == (
        "✅ **Rebeu2Konoha#HAR** est maintenant surveillé !"
    )
    assert names(db) == ["Rebeu2Konoha#HAR"]


async def test_joueur_deja_suivi_avec_une_autre_casse(bot, cmds, db) -> None:
    for guild_id in (GUILD_ID, GUILD_2):
        db.add_player("rebeu2konoha", "har", PA, guild_id)
    db.update_streak(PA, GUILD_ID, 4)

    reply = await add(bot, cmds, "REBEU2KONOHA", "Har")

    assert reply == "⚠️ **Rebeu2Konoha#HAR** est déjà dans la liste de surveillance."
    assert names(db) == names(db, GUILD_2) == ["Rebeu2Konoha#HAR"]  # corrigé, sans doublon
    assert db.list_players(GUILD_ID)[0].streak == 4  # suivi conservé


async def test_add_ne_remet_pas_un_ancien_pseudo(bot, cmds, db, riot) -> None:
    """Le nom trouvé par /add peut venir du cache : il ne remplace pas un pseudo plus récent."""
    db.add_player("NouveauNom", "EUW", PA, GUILD_ID)
    assert "**NouveauNom#EUW** est déjà" in await add(bot, cmds, "rebeu2konoha", "har")
    assert names(db) == ["NouveauNom#EUW"]


async def test_add_avec_membre_sur_un_joueur_renomme(bot, cmds, db) -> None:
    db.add_player("NouveauNom", "EUW", PA, GUILD_ID)
    user = types.SimpleNamespace(id=USER_ID)
    assert f"<@{USER_ID}>" in await add(bot, cmds, "rebeu2konoha", "har", user)
    assert db.player_by_puuid(PA, GUILD_ID).discord_id == USER_ID


async def test_joueur_non_suivi(bot, cmds) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, it, "rebeu2konoha", "har")
    assert embeds_of(it.sent[0])[0].author.name == "Rebeu2Konoha#HAR"


async def test_remove_affiche_le_nom_enregistre(bot, cmds, db) -> None:
    db.add_player(*EXACT, PA, GUILD_ID)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.remove, it, "rebeu2konoha", "har")
    assert it.sent[0]["content"] == "🗑️ **Rebeu2Konoha#HAR** a été retiré de la surveillance."
    assert names(db) == []


async def test_la_boucle_corrige_les_joueurs_existants(bot, tracking, db) -> None:
    db.add_player("rebeu2konoha", "har", PA, GUILD_ID)
    db.set_channel(GUILD_ID, 10)
    await tracking.run_cycle()
    assert names(db) == ["Rebeu2Konoha#HAR"]


# ── Retrouver un joueur par un nom tapé autrement que son nom exact ──
TYPED = [
    (("hideonbush", "kr1"), ("Hide on bush", "KR1")),  # espaces
    (("élan", "euw"), ("Élan", "EUW")),  # majuscule accentuée : hors ASCII
]


@pytest.fixture(params=TYPED, ids=["espaces", "accent"])
def typed(request, riot, monkeypatch) -> tuple[str, str]:
    """Nom tapé par l'utilisateur ; Riot répond avec le nom exact."""
    typed, exact = request.param

    async def get_player(riot_id: str, tag: str) -> PlayerRef:
        assert PlayerRef(riot_id, tag, PA).same_name(PlayerRef(*exact, PA))
        return PlayerRef(*exact, PA)

    monkeypatch.setattr(riot, "get_player", get_player)
    riot.accounts[PA] = exact
    return typed


@pytest.mark.parametrize("with_tag", [True, False])
async def test_add_puis_remove(bot, cmds, db, riot, typed, with_tag) -> None:
    assert (await add(bot, cmds, *typed)).startswith("✅")
    exact = PlayerRef(*riot.accounts[PA], PA)
    assert names(db) == [exact.display]
    db.record_match_result(PA, GUILD_ID, "EUW1_1", True, 1000)

    it = FakeInteraction(bot)
    await invoke(cmds, cmds.remove, it, typed[0], typed[1] if with_tag else None)
    assert it.sent[0]["content"] == f"🗑️ **{exact.display}** a été retiré de la surveillance."
    assert names(db) == []
    assert db.results_between(GUILD_ID, 0, 2000) == []  # résultats effacés aussi


@pytest.mark.parametrize("with_tag", [True, False])
async def test_add_puis_link_et_unlink(bot, cmds, db, typed, with_tag) -> None:
    await add(bot, cmds, *typed)
    args = (typed[0], typed[1] if with_tag else None)

    it = FakeInteraction(bot)
    await invoke(cmds, cmds.link, it, *args)
    assert it.sent[0]["content"].startswith("🔗 **")
    assert db.player_by_puuid(PA, GUILD_ID).discord_id == USER_ID

    await invoke(cmds, cmds.unlink, FakeInteraction(bot), *args)
    assert db.player_by_puuid(PA, GUILD_ID).discord_id is None


async def test_add_deux_fois(bot, cmds, db, typed) -> None:
    await add(bot, cmds, *typed)
    bot.max_players = 1  # déjà suivi : pas « limite atteinte »
    assert "est déjà" in await add(bot, cmds, *typed)
    assert len(names(db)) == 1


async def test_prefixe_remove(prefix, db) -> None:  # noqa: F811
    db.add_player("Hide on bush", "KR1", "puuid-H", GUILD_ID)
    for text in ("hideonbush#kr1", "hideonbush", "HIDE ON BUSH#KR1"):
        db.add_player("Hide on bush", "KR1", "puuid-H", GUILD_ID)
        (reply,) = await send(prefix, f"$remove {text}", author=member(USER_ID))
        assert reply["content"].startswith("🗑️ **Hide on bush#KR1**"), text


def test_remove_ne_touche_pas_aux_autres(db) -> None:
    db.add_player("Hide on bush", "KR1", "p1", GUILD_ID)
    db.add_player("Hide on bush", "KR2", "p2", GUILD_ID)
    db.add_player("Hide on bush", "KR1", "p1", GUILD_2)
    assert db.remove_player("hideonbush", "kr1", GUILD_ID) is True
    assert names(db) == ["Hide on bush#KR2"] and names(db, GUILD_2) == ["Hide on bush#KR1"]
    assert db.remove_player("hideonbush", "kr1", GUILD_ID) is False


async def test_autocompletion(bot, cmds, db) -> None:
    db.add_player("Hide on bush", "KR1", "p1", GUILD_ID)
    db.add_player("Élan", "EUW", "p2", GUILD_ID)
    for text, expected in (("hideon", "Hide on bush"), ("éla", "Élan")):
        choices = await cmds._riot_id_autocomplete(FakeInteraction(bot), text)
        assert [c.value for c in choices] == [expected]
    choices = await cmds._tag_autocomplete(FakeInteraction(bot, riot_id="hideonbush"), "")
    assert [c.value for c in choices] == ["KR1"]


def test_accent_compose_ou_decompose() -> None:
    assert name_key("E\u0301lan") == name_key("élan")
