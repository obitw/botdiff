"""Requêtes Riot de la boucle de suivi : historique sauté en pleine partie, détails demandés en même temps."""

from __future__ import annotations

import asyncio

import pytest

from cogs.tracking import IDLE_RECHECK_SECONDS, MID_GAME_SKIP_SECONDS, RECENT_GAME_WINDOW_SECONDS
from riot_api import RiotAPIError

from .conftest import CHANNEL_2, GUILD_2, PA, PB, buttons_of, make_live_game, variants_of

START_S = 1_700_000_000  # début des parties de make_live_game (gameStartTime en ms)


def in_game(riot, puuid: str, start_ms: int = START_S * 1000) -> None:
    riot.live_games[puuid] = {**make_live_game(1, [(puuid, 103, 100)]), "gameStartTime": start_ms}


def is_end_alert(message) -> bool:
    """Alerte de fin de partie : la seule avec un bouton Détails (celle de début a les pronos)."""
    return any(
        (getattr(button, "item", button).custom_id or "").startswith("details:")
        for button in buttons_of(message)
    )


async def ids_requested(tracking, riot, now: float) -> int:
    riot.calls.clear()
    await tracking.run_cycle(now=now)
    return riot.calls["match_ids"]


async def test_historique_saute_en_pleine_partie(tracked_bot, tracking, riot) -> None:
    in_game(riot, PA)
    # Bob ne joue pas : son historique est toujours demandé.
    assert await ids_requested(tracking, riot, START_S + MID_GAME_SKIP_SECONDS) == 1


@pytest.mark.parametrize(
    ("start_ms", "elapsed"),
    [
        (START_S * 1000, MID_GAME_SKIP_SECONDS - 60),  # partie récente : la précédente peut encore arriver
        (0, 3600),  # écran de chargement : pas d'heure de début
    ],
)
async def test_historique_demande_en_debut_de_partie(tracked_bot, tracking, riot, start_ms, elapsed) -> None:
    in_game(riot, PA, start_ms)
    assert await ids_requested(tracking, riot, START_S + elapsed) == 2


async def test_historique_demande_si_spectator_en_erreur(tracked_bot, tracking, riot) -> None:
    riot.fail_live[PA] = RiotAPIError(503, "down")
    assert await ids_requested(tracking, riot, START_S + 3600) == 2


async def test_fin_de_partie_detectee_des_qu_elle_est_finie(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle(now=START_S)  # premier passage : état initial
    in_game(riot, PA)
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]  # ne devrait pas être lu en pleine partie
    await tracking.run_cycle(now=START_S + MID_GAME_SKIP_SECONDS)
    assert not any(is_end_alert(m) for m in channel.sent)  # pas d'alerte de fin : historique pas lu

    del riot.live_games[PA]
    await tracking.run_cycle(now=START_S + 1800)
    assert any(is_end_alert(m) for m in channel.sent)  # alerte de fin de partie


async def test_details_des_parties_demandes_en_meme_temps(tracked_bot, tracking, riot, channel) -> None:
    await tracking.run_cycle()
    riot.match_ids = {PA: ["EUW1_400", "EUW1_100"], PB: ["EUW1_301", "EUW1_300", "EUW1_100"]}
    in_flight, peak = 0, 0
    fetch = riot.get_match_detail

    async def slow_detail(match_id: str):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return await fetch(match_id)

    riot.get_match_detail = slow_detail
    await tracking.run_cycle()

    assert peak == 3
    # Alertes toujours dans l'ordre chronologique des parties.
    alerts = [m for m in channel.sent if is_end_alert(m)]
    assert [_match_id(m) for m in alerts] == ["EUW1_300", "EUW1_301", "EUW1_400"]


def _match_id(message) -> str:
    """Partie d'une alerte, d'après son bouton « Détails » (custom_id details:<match_id>)."""
    ids = [getattr(child, "item", child).custom_id or "" for child in buttons_of(message)]
    return next(cid for cid in ids if cid.startswith("details:")).removeprefix("details:")


# ── Joueurs qui ne jouent pas : historique redemandé au plus toutes les 10 min ──
@pytest.fixture
def idle_skip(monkeypatch) -> None:
    monkeypatch.setattr("cogs.tracking.IDLE_RECHECK_SECONDS", IDLE_RECHECK_SECONDS)


async def test_joueurs_inactifs_verifies_toutes_les_10_min(tracked_bot, tracking, riot, idle_skip) -> None:
    assert await ids_requested(tracking, riot, START_S) == 2  # premier cycle : tout le monde
    assert await ids_requested(tracking, riot, START_S + 120) == 0
    assert await ids_requested(tracking, riot, START_S + IDLE_RECHECK_SECONDS - 1) == 0
    assert await ids_requested(tracking, riot, START_S + IDLE_RECHECK_SECONDS) == 2  # secours


async def test_historique_guette_apres_une_partie(tracked_bot, tracking, riot, idle_skip) -> None:
    await ids_requested(tracking, riot, START_S)
    in_game(riot, PA)
    assert await ids_requested(tracking, riot, START_S + 120) == 1  # début de partie : Alice seulement
    del riot.live_games[PA]
    # Partie finie : Alice est vérifiée à chaque cycle tant que Riot n'a pas publié la partie.
    assert await ids_requested(tracking, riot, START_S + 240) == 1
    assert await ids_requested(tracking, riot, START_S + 360) == 1
    assert await ids_requested(tracking, riot, START_S + 120 + RECENT_GAME_WINDOW_SECONDS) == 2  # secours


async def test_guet_arrete_quand_la_partie_est_publiee(
    tracked_bot, tracking, riot, idle_skip, channel
) -> None:
    await ids_requested(tracking, riot, START_S)
    in_game(riot, PA)
    await ids_requested(tracking, riot, START_S + 120)
    del riot.live_games[PA]
    riot.match_ids[PA] = ["EUW1_400", *riot.match_ids[PA]]  # partie sans Bob
    assert await ids_requested(tracking, riot, START_S + 240) == 1
    assert any(is_end_alert(m) for m in channel.sent)  # partie annoncée
    assert await ids_requested(tracking, riot, START_S + 360) == 0  # plus besoin de guetter


async def test_spectator_en_erreur_historique_toujours_demande(
    tracked_bot, tracking, riot, idle_skip
) -> None:
    await ids_requested(tracking, riot, START_S)
    riot.fail_live[PA] = RiotAPIError(503, "down")
    assert await ids_requested(tracking, riot, START_S + 120) == 1


# ── Joueurs d'une même partie, dont un que Spectator ne voit pas ──
async def test_meme_partie_une_seule_alerte_si_spectator_rate_un_joueur(
    tracked_bot, tracking, riot, idle_skip, channel
) -> None:
    await ids_requested(tracking, riot, START_S)
    in_game(riot, PA)  # Bob joue avec Alice, mais Spectator ne le voit pas
    await ids_requested(tracking, riot, START_S + 120)
    del riot.live_games[PA]
    # Bob a aussi fini une partie sans Alice, découverte en relisant son historique.
    riot.match_ids = {PA: ["EUW1_200", "EUW1_100"], PB: ["EUW1_300", "EUW1_200", "EUW1_100"]}
    assert await ids_requested(tracking, riot, START_S + 240) == 2

    alerts = [m for m in channel.sent if is_end_alert(m)]
    assert [_match_id(m) for m in alerts] == ["EUW1_200", "EUW1_300"]
    assert alerts[0]["content"] in variants_of("game_won_many_ranked", names="**Alice#EUW**, **Bob#EUW**")

    await tracking.run_cycle(now=START_S + 240 + IDLE_RECHECK_SECONDS)
    assert len([m for m in channel.sent if is_end_alert(m)]) == 2  # pas de doublon ensuite


async def test_historique_du_coequipier_en_retard_relu_au_cycle_suivant(
    tracked_bot, tracking, riot, idle_skip, channel
) -> None:
    await ids_requested(tracking, riot, START_S)
    in_game(riot, PA)
    await ids_requested(tracking, riot, START_S + 120)
    del riot.live_games[PA]
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]  # pas encore publiée chez Bob
    await ids_requested(tracking, riot, START_S + 240)
    riot.match_ids[PB] = ["EUW1_200", "EUW1_100"]
    assert await ids_requested(tracking, riot, START_S + 360) == 1

    alerts = [m for m in channel.sent if is_end_alert(m)]
    assert [_match_id(m) for m in alerts] == ["EUW1_200", "EUW1_200"]


async def test_coequipier_relu_une_seule_fois_pour_deux_serveurs(
    tracked_bot, tracking, riot, db, idle_skip, channel, channel_2
) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.add_player("Bob", "EUW", PB, GUILD_2)
    db.set_channel(GUILD_2, CHANNEL_2)
    await ids_requested(tracking, riot, START_S)
    in_game(riot, PA)
    await ids_requested(tracking, riot, START_S + 120)
    del riot.live_games[PA]
    riot.match_ids = {PA: ["EUW1_200", "EUW1_100"], PB: ["EUW1_200", "EUW1_100"]}
    assert await ids_requested(tracking, riot, START_S + 240) == 2

    for salon in (channel, channel_2):
        alerts = [m for m in salon.sent if is_end_alert(m)]
        assert len(alerts) == 1
        assert len(alerts[0]["files"]) == 2
