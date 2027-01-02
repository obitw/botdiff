"""Tests de la boucle de suivi (détection des matchs, streaks, rangs)."""

from __future__ import annotations

import asyncio

import cogs.tracking as tracking_mod
from models import Match
from riot_api import RiotAPIError

from .conftest import (
    CHANNEL_2,
    GUILD_2,
    GUILD_ID,
    MATCHES,
    PA,
    PB,
    button_labels,
    buttons_of,
    embeds_of,
    files_of,
    make_match,
    make_participant,
    variants_of,
)


def players_by_puuid(b, guild_id=GUILD_ID):
    return {p.puuid: p for p in b.db.list_players(guild_id)}


async def test_premier_passage_initialise_sans_alerte(tracked_bot, tracking, channel) -> None:
    await tracking.run_cycle()

    assert channel.sent == []
    players = players_by_puuid(tracked_bot)
    assert players[PA].last_match_id == "EUW1_100"
    assert (players[PA].solo_tier, players[PA].solo_rank) == ("GOLD", "I")
    assert (players[PB].solo_tier, players[PB].solo_rank) == ("SILVER", "II")


async def test_aucun_nouveau_match_aucune_alerte(tracked_bot, tracking, channel) -> None:
    await tracking.run_cycle()
    await tracking.run_cycle()
    assert channel.sent == []


async def test_premade_un_seul_message_et_changements_de_rang(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    riot.match_ids = {PA: ["EUW1_200", "EUW1_100"], PB: ["EUW1_200", "EUW1_100"]}
    riot.ranks = {PA: ("PLATINUM", "IV"), PB: ("SILVER", "I")}

    await tracking.run_cycle()

    alert, tier_up, division_up = channel.sent
    assert alert["content"] in variants_of("game_won_many_ranked", names="**Alice#EUW**, **Bob#EUW**")
    assert len(embeds_of(alert)) == 2
    assert files_of(alert) == ["match_0.png", "match_1.png"]
    assert button_labels(alert) == ["Alice", "Bob", "Détails"]
    # Changement de tier → bannière image.
    assert tier_up["content"] in variants_of("tier_up", name="**Alice#EUW**", old="Or I", new="Platine IV")
    assert files_of(tier_up) == ["rank_change.webp"]
    # Changement de division → simple texte.
    assert division_up["content"] in variants_of(
        "rank_up", name="**Bob#EUW**", old="Argent II", new="Argent I"
    )

    players = players_by_puuid(tracked_bot)
    assert players[PA].last_match_id == "EUW1_200"
    assert players[PA].streak == 1
    assert (players[PA].solo_tier, players[PA].solo_rank) == ("PLATINUM", "IV")
    assert (players[PB].solo_tier, players[PB].solo_rank) == ("SILVER", "I")


async def test_champion_de_la_derniere_classee_dans_l_alerte_de_rang(
    tracked_bot, tracking, riot, channel, monkeypatch
) -> None:
    asked = []
    build = tracking_mod.build_rank_change_card

    async def spy(*args):
        asked.append(args[-1])
        return await build(*args)

    monkeypatch.setattr(tracking_mod, "build_rank_change_card", spy)
    await tracking.run_cycle()
    riot.match_ids = {PA: ["EUW1_200", "EUW1_100"]}
    riot.ranks = {PA: ("PLATINUM", "IV")}
    await tracking.run_cycle()
    assert asked == [Match.from_api(MATCHES["EUW1_200"]).participant(PA).champion]


async def test_carte_de_partie(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.lps[PA] = 72

    await tracking.run_cycle()

    embed = embeds_of(channel.sent[0])[0]
    assert embed.description == (
        "### Ahri · Victoire\n**5 / 2 / 7**\n**+22 LP** · Or I, 72 LP\n"
        "-# 5.3 CS/min · 20,000 dégâts · 20 vision"
    )
    assert players_by_puuid(tracked_bot)[PA].solo_lp == 72
    assert embed.footer.text == "Classée Solo/Duo · 30m 00s"
    assert files_of(channel.sent[0]) == ["match_0.png"]


async def test_remake_ignore(tracked_bot, tracking, riot, channel) -> None:
    riot.ranks[PB] = ("SILVER", "IV")
    await tracking.run_cycle()
    riot.match_ids[PB] = ["EUW1_301", "EUW1_300", "EUW1_250", "EUW1_100"]
    riot.ranks[PB] = ("BRONZE", "I")

    await tracking.run_cycle()

    alerts = [m for m in channel.sent if buttons_of(m)]
    assert [embeds_of(m)[0].description.split("\n")[0] for m in alerts] == [
        "### Lux · Défaite",
        "### Lux · Défaite",
    ]
    assert players_by_puuid(tracked_bot)[PB].streak == -2
    assert channel.sent[-1]["content"] in variants_of(
        "tier_down", name="**Bob#EUW**", old="Argent IV", new="Bronze I"
    )


async def test_streak_affiche_a_partir_de_3(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    db.update_streak(PB, GUILD_ID, -2)
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]

    await tracking.run_cycle()

    assert "3 défaites d'affilée" in embeds_of(channel.sent[0])[0].description


async def test_rang_verifie_seulement_apres_une_classee_solo(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    league_calls = riot.calls["league"]
    riot.match_ids[PA] = ["EUW1_400", "EUW1_100"]  # ARAM
    riot.ranks[PA] = ("PLATINUM", "IV")

    await tracking.run_cycle()

    assert riot.calls["league"] == league_calls
    assert len(channel.sent) == 1  # l'alerte, pas de message de rang


async def test_erreur_api_sur_un_joueur_n_empeche_pas_les_autres(
    tracked_bot, tracking, riot, channel
) -> None:
    await tracking.run_cycle()
    riot.fail_match_ids[PA] = RiotAPIError(0, "réseau")
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]

    await tracking.run_cycle()

    assert len(channel.sent) == 1
    assert "Bob#EUW" in channel.sent[0]["content"]


async def test_erreur_imprevue_ne_fait_pas_planter_le_cycle(tracked_bot, tracking, riot, channel) -> None:
    """Régression : une exception non-Riot arrêtait définitivement la boucle."""
    await tracking.run_cycle()
    riot.fail_match_ids[PA] = KeyError("champ manquant")
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]

    await tracking.run_cycle()

    assert len(channel.sent) == 1
    assert "Bob#EUW" in channel.sent[0]["content"]


async def test_match_introuvable_n_empeche_pas_les_autres(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    riot.match_ids[PB] = ["EUW1_300", "EUW1_999", "EUW1_100"]

    await tracking.run_cycle()

    assert len(channel.sent) == 1


async def test_sans_salon_configure_pas_d_alerte_ni_requete(bot, tracking, db, riot, channel) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    await tracking.run_cycle()
    assert channel.sent == []
    assert riot.calls["match_ids"] == 0


async def test_joueur_sur_deux_serveurs_une_seule_requete(
    tracked_bot, tracking, db, riot, channel, channel_2
) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.set_channel(GUILD_2, CHANNEL_2)
    await tracking.run_cycle()
    riot.calls.clear()
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.ranks[PA] = ("GOLD", "I")

    await tracking.run_cycle()

    # Alice : 1 requête d'historique pour les 2 serveurs ; Bob : 1, plus 1 relecture car il était
    # dans la partie d'Alice sans qu'elle soit encore dans son historique.
    assert riot.calls["match_ids"] == 3
    assert riot.calls["match_detail"] == 1
    assert riot.calls["league"] == 1
    assert len(channel.sent) == 1 and len(channel_2.sent) == 1
    assert players_by_puuid(tracked_bot, GUILD_2)[PA].last_match_id == "EUW1_200"


async def test_la_boucle_redemarre_apres_un_plantage(bot, tracking, monkeypatch) -> None:
    calls = 0

    async def boom() -> None:
        nonlocal calls
        calls += 1
        raise RuntimeError("boom")

    real_sleep = asyncio.sleep
    monkeypatch.setattr(tracking_mod.asyncio, "sleep", lambda s: real_sleep(0))
    monkeypatch.setattr(tracking, "run_cycle", boom)

    async def ready() -> None:
        return None

    monkeypatch.setattr(bot, "wait_until_ready", ready)

    tracking.check_matches.start()
    try:
        for _ in range(100):
            if calls >= 3:
                break
            await real_sleep(0.01)
    finally:
        tracking.check_matches.cancel()
    assert calls >= 3


async def test_lp_perdus_meme_en_changeant_de_division(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()  # Silver II, 50 LP
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]
    riot.ranks[PB] = ("SILVER", "III")
    riot.lps[PB] = 75

    await tracking.run_cycle()

    assert "**−75 LP** · Argent III, 75 LP" in embeds_of(channel.sent[0])[0].description


async def test_lp_seulement_sur_la_derniere_classee_du_cycle(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    riot.match_ids[PB] = ["EUW1_301", "EUW1_300", "EUW1_100"]
    riot.lps[PB] = 10

    await tracking.run_cycle()

    alerts = [embeds_of(m)[0].description for m in channel.sent if buttons_of(m)]
    assert "LP" not in alerts[0]
    assert "**−40 LP**" in alerts[1]
    assert riot.calls["league"] == 3  # 2 au premier passage, 1 pour Bob


async def test_pas_de_lp_hors_classee_solo(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_400", "EUW1_100"]  # ARAM

    await tracking.run_cycle()

    assert "LP" not in embeds_of(channel.sent[0])[0].description


async def test_classee_flex_lp_et_rang_flex(tracked_bot, tracking, riot, db, channel) -> None:
    riot.flex_ranks[PA] = ("SILVER", "I", 80)
    await tracking.run_cycle()  # premier passage : rangs Solo/Duo et Flex enregistrés
    alice = players_by_puuid(tracked_bot)[PA]
    assert (alice.flex_tier, alice.flex_rank, alice.flex_lp) == ("SILVER", "I", 80)

    riot.match_ids[PA] = ["EUW1_440", "EUW1_100"]
    riot.flex_ranks[PA] = ("GOLD", "IV", 5)
    await tracking.run_cycle()

    alert, tier_up = channel.sent
    assert alert["content"] in variants_of("game_won_ranked", names="**Alice#EUW**")
    assert "**+25 LP** · Or IV, 5 LP" in embeds_of(alert)[0].description
    assert tier_up["content"] in variants_of(
        "tier_up", name="**Alice#EUW**", old="Argent I (Flex)", new="Or IV (Flex)"
    )
    alice = players_by_puuid(tracked_bot)[PA]
    assert (alice.flex_tier, alice.flex_rank, alice.flex_lp) == ("GOLD", "IV", 5)
    assert (alice.solo_tier, alice.solo_rank) == ("GOLD", "I")  # Solo/Duo intact
    # LP gardés pour les récaps : ceux du Solo/Duo seulement. La file est enregistrée.
    (game,) = db.games_after(PA, GUILD_ID, 0)
    assert (game.lp_delta, game.queue_id) == (None, 440)


async def test_arene_place_finale(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_1700", "EUW1_100"]

    await tracking.run_cycle()

    (alert,) = channel.sent
    assert alert["content"] in variants_of("game_won_arena", names="**Alice#EUW**")
    assert embeds_of(alert)[0].description.startswith("### Ahri · 2ᵉ place")


async def test_alerte_tilt_a_4_defaites(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    db.update_streak(PB, GUILD_ID, -3)
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]

    await tracking.run_cycle()

    (alert,) = channel.sent  # un seul message : l'animation finit sur la carte de la partie
    assert alert.get("view") is not None
    assert alert["content"] in variants_of("tilt_ranked", player="Bob#EUW", count=4)
    assert files_of(alert) == ["match_0.webp"]


async def test_tilt_dans_une_partie_a_plusieurs(
    tracked_bot, tracking, riot, db, channel, monkeypatch
) -> None:
    """Seul le joueur en série a l'animation, et la phrase de tilt s'ajoute au résultat."""
    lost = [make_participant(PA, 100, False), make_participant(PB, 100, False, "Lux")]
    monkeypatch.setitem(MATCHES, "EUW1_300", make_match("EUW1_300", lost))
    await tracking.run_cycle()
    db.update_streak(PB, GUILD_ID, -3)
    riot.match_ids = {PA: ["EUW1_300", "EUW1_100"], PB: ["EUW1_300", "EUW1_100"]}
    await tracking.run_cycle()
    (alert,) = channel.sent
    lines = alert["content"].split("\n")
    assert "**Alice#EUW**" in lines[0] and "**Bob#EUW**" in lines[0]
    assert lines[1] in variants_of("tilt_ranked", player="Bob#EUW", count=4)
    assert files_of(alert) == ["match_0.png", "match_1.webp"]


async def test_alerte_tilt_une_seule_fois_par_serie(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    db.update_streak(PB, GUILD_ID, -4)
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]

    await tracking.run_cycle()

    tilts = variants_of("tilt_ranked", player="Bob#EUW", count=4)
    assert not any(m["content"] in tilts for m in channel.sent)
    assert files_of(channel.sent[0]) == ["match_0.png"]
    assert players_by_puuid(tracked_bot)[PB].streak == -5


async def test_deux_alertes_de_suite_ont_des_phrases_differentes(
    tracked_bot, tracking, riot, channel
) -> None:
    await tracking.run_cycle()
    riot.match_ids[PB] = ["EUW1_301", "EUW1_300", "EUW1_100"]  # deux parties de Bob

    await tracking.run_cycle()

    first, second = (m["content"] for m in channel.sent if buttons_of(m))
    assert first != second
    assert {first, second} <= variants_of("game_lost_ranked", names="**Bob#EUW**")


async def test_aram_alerte_sans_toucher_a_la_serie(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    db.update_streak(PA, GUILD_ID, -3)
    riot.match_ids[PA] = ["EUW1_402", "EUW1_100"]

    await tracking.run_cycle()

    # La carte de fin de partie est envoyée, sans série ni alerte tilt.
    (alert,) = channel.sent
    assert "d'affilée" not in embeds_of(alert)[0].description
    assert players_by_puuid(tracked_bot)[PA].streak == -3


async def test_riot_id_change_lu_dans_la_partie(tracked_bot, tracking, riot, channel, monkeypatch) -> None:
    await tracking.run_cycle()  # Riot ID relu ici (Alice#EUW) : pas avant demain
    renamed = {**make_participant(PA, 100, True), "riotIdGameName": "Alicia", "riotIdTagline": "FR1"}
    monkeypatch.setitem(MATCHES, "EUW1_500", make_match("EUW1_500", [renamed]))
    riot.match_ids[PA] = ["EUW1_500", "EUW1_100"]

    await tracking.run_cycle()

    assert channel.sent[0]["content"] in variants_of("game_won_ranked", names="**Alicia#FR1**")
    player = players_by_puuid(tracked_bot)[PA]
    assert (player.riot_id, player.tag) == ("Alicia", "FR1")


async def test_riot_id_relu_une_fois_par_jour(tracked_bot, tracking, riot, monkeypatch) -> None:
    monkeypatch.setattr(tracking_mod, "RIOT_ID_REFRESH_PER_CYCLE", 1)
    looked_up: list[str] = []
    real_lookup = riot.get_account_by_puuid

    async def lookup(puuid: str):
        looked_up.append(puuid)
        return await real_lookup(puuid)

    riot.get_account_by_puuid = lookup
    riot.accounts[PB] = ("Robert", "EUW")

    await tracking.run_cycle(now=1000)  # un compte par cycle
    await tracking.run_cycle(now=1120)
    await tracking.run_cycle(now=1240)  # les deux sont à jour : plus de requête
    assert looked_up == [PA, PB]
    assert players_by_puuid(tracked_bot)[PB].riot_id == "Robert"

    await tracking.run_cycle(now=1000 + tracking_mod.RIOT_ID_REFRESH_SECONDS)
    assert looked_up == [PA, PB, PA]


async def test_riot_id_introuvable_ne_bloque_pas_le_cycle(tracked_bot, tracking, riot) -> None:
    del riot.accounts[PA]  # get_account_by_puuid → 404

    await tracking.run_cycle()

    assert players_by_puuid(tracked_bot)[PA].riot_id == "Alice"


async def test_joueurs_de_serveurs_differents(tracked_bot, tracking, riot, channel) -> None:
    riot.platforms[PB] = "kr"  # Alice sur EUW, Bob sur KR

    await tracking.run_cycle()

    calls = set(riot.platform_calls)
    assert {("live", "euw1"), ("ids", "europe"), ("league", "euw1")} <= calls
    assert {("live", "kr"), ("ids", "asia"), ("league", "kr")} <= calls
    assert riot.calls["active_region"] == 2  # une fois par compte, gardé ensuite
    await tracking.run_cycle()
    assert riot.calls["active_region"] == 2
