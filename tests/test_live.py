"""Alerte « en game » : un joueur suivi vient de lancer une partie (Spectator-V5)."""

from __future__ import annotations

import logging
import time

import pytest

from cogs.tracking import TrackingCog
from embeds.live import live_key
from models import LiveGame
from riot_api import RiotAPI, RiotAPIError

from .conftest import (
    CHANNEL_2,
    CHANNEL_ID,
    GUILD_2,
    GUILD_ID,
    PA,
    PB,
    embeds_of,
    files_of,
    make_live_game,
    variants_of,
)

AHRI, WUKONG = 103, 62


async def test_alerte_quand_un_joueur_lance_une_partie(tracked_bot, tracking, riot, channel, db) -> None:
    db.update_rank(PA, GUILD_ID, "GOLD", "I", 50)
    db.update_streak(PA, GUILD_ID, 3)
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100), ("x", WUKONG, 200)])

    await tracking.run_cycle()

    (alert,) = channel.sent
    assert alert["content"] in variants_of("game_started_ranked", names="**Alice#EUW**")
    embed = embeds_of(alert)[0]
    assert embed.title is None  # la phrase le dit déjà
    assert embed.description == "**Ahri** · Or I · 3 victoires d'affilée"
    assert embed.footer.text == "Classée Solo/Duo"
    assert files_of(alert) == ["live.png"]


async def test_membre_lie_cite_sans_etre_notifie(tracked_bot, tracking, riot, channel, db) -> None:
    db.link_discord(PA, GUILD_ID, 42)
    await tracking.run_cycle()
    game = make_live_game(200, [(PA, AHRI, 100), (PB, WUKONG, 100)])
    riot.live_games = {PA: game, PB: game}
    await tracking.run_cycle()
    riot.live_games.clear()
    riot.match_ids = {PA: ["EUW1_200", "EUW1_100"], PB: ["EUW1_200", "EUW1_100"]}
    await tracking.run_cycle()

    start, end = channel.sent[:2]
    names = "<@42>, **Bob#EUW**"  # Bob n'est lié à personne
    assert start["content"].split("\n")[0] in variants_of("game_started_many_ranked", names=names)
    assert end["content"].split("\n")[0] in variants_of("game_won_many_ranked", names=names)
    for alert in (start, end):
        mentions = alert["allowed_mentions"]
        assert not (mentions.users or mentions.roles or mentions.everyone or mentions.replied_user)


async def test_une_seule_alerte_par_partie(tracked_bot, tracking, riot, channel) -> None:
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    await tracking.run_cycle()
    # Même après un redémarrage : la partie annoncée est gardée en base.
    await TrackingCog(tracked_bot).run_cycle()
    assert len(channel.sent) == 1

    riot.live_games[PA] = make_live_game(2, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    assert len(channel.sent) == 2


async def test_joueurs_suivis_dans_la_meme_partie(tracked_bot, tracking, riot, channel) -> None:
    game = make_live_game(1, [(PA, AHRI, 100), (PB, WUKONG, 200)])
    riot.live_games = {PA: game, PB: game}

    await tracking.run_cycle()

    (alert,) = channel.sent
    intro, queue = alert["content"].split("\n")
    assert intro in variants_of("game_started_versus", names="**Alice#EUW**, **Bob#EUW**")
    assert queue == "-# Classée Solo/Duo · Dans des équipes opposées"
    assert embeds_of(alert)[0].description == (
        "🔹 **Alice#EUW** · Ahri · Non classé\n"
        "🔸 **Bob#EUW** · Wukong · Non classé\n"
        "-# Dans des équipes opposées"
    )


async def test_rang_flex_en_flex(tracked_bot, tracking, riot, channel, db) -> None:
    db.update_rank(PA, GUILD_ID, "GOLD", "I", 50)
    db.update_flex_rank(PA, GUILD_ID, "SILVER", "III", 20)
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)], queue=440)

    await tracking.run_cycle()

    assert embeds_of(channel.sent[0])[0].description == "**Ahri** · Argent III"


@pytest.mark.parametrize("queue", [450, 480])  # ARAM, Swiftplay
async def test_rang_seulement_en_classee(tracked_bot, tracking, riot, channel, db, queue) -> None:
    db.update_rank(PA, GUILD_ID, "GOLD", "I", 50)
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)], queue=queue)

    await tracking.run_cycle()

    (alert,) = channel.sent
    description = embeds_of(alert)[0].description
    assert description.startswith("**Ahri**")
    assert "Or I" not in description


async def test_aram_ni_serie_ni_phrase_de_classee(tracked_bot, tracking, riot, channel, db) -> None:
    db.update_streak(PA, GUILD_ID, 3)
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)], queue=450)

    await tracking.run_cycle()

    (alert,) = channel.sent
    assert alert["content"] in variants_of("game_started_aram", names="**Alice#EUW**")
    assert embeds_of(alert)[0].description == "**Ahri**"


async def test_champion_inconnu(tracked_bot, tracking, riot, channel) -> None:
    riot.live_games[PA] = make_live_game(1, [(PA, 9999, 100)], queue=450)
    await tracking.run_cycle()
    embed = embeds_of(channel.sent[0])[0]
    assert embed.description.startswith("**#9999**")
    assert embed.footer.text == "ARAM"
    assert embed.thumbnail.url is None


@pytest.mark.parametrize(
    "game",
    [
        make_live_game(1, [(PA, AHRI, 100)], queue=0, game_type="CUSTOM_GAME"),
        {**make_live_game(1, [(PA, AHRI, 100)], queue=0), "gameMode": "PRACTICETOOL"},
    ],
)
async def test_pas_d_alerte_pour_les_parties_personnalisees(
    tracked_bot, tracking, riot, channel, game
) -> None:
    riot.live_games[PA] = game
    await tracking.run_cycle()
    assert channel.sent == []


async def test_erreur_spectator_n_empeche_pas_les_autres(tracked_bot, tracking, riot, channel) -> None:
    riot.fail_live[PA] = RiotAPIError(500, "boom")
    riot.live_games[PB] = make_live_game(1, [(PB, AHRI, 100)])
    await tracking.run_cycle()
    (alert,) = channel.sent
    assert alert["content"] in variants_of("game_started_ranked", names="**Bob#EUW**")


async def test_panne_spectator_un_seul_avertissement_par_cycle(bot, db, riot, tracking, caplog) -> None:
    for guild, chan in ((GUILD_ID, CHANNEL_ID), (GUILD_2, CHANNEL_2)):
        db.add_player("Alice", "EUW", PA, guild)
        db.add_player("Bob", "EUW", PB, guild)
        db.set_channel(guild, chan)
    riot.fail_live[PA] = RiotAPIError(503, "Service Unavailable")
    riot.fail_live[PB] = RiotAPIError(503, "Service Unavailable")

    await tracking.run_cycle()

    logs = [r for r in caplog.records if r.name.startswith("botdiff") and r.levelno >= logging.WARNING]
    (warning,) = logs
    assert warning.levelno == logging.WARNING
    assert warning.getMessage() == (
        "Spectator indisponible côté Riot (statut 503) : partie en cours inconnue pour 2 joueur(s)."
    )


async def test_un_appel_spectator_par_joueur_et_par_cycle(bot, db, riot, tracking) -> None:
    for guild, chan in ((GUILD_ID, CHANNEL_ID), (GUILD_2, CHANNEL_2)):
        db.add_player("Alice", "EUW", PA, guild)
        db.set_channel(guild, chan)
    await tracking.run_cycle()
    assert riot.calls["live"] == 1


async def test_get_active_game_404_veut_dire_pas_en_partie(monkeypatch) -> None:
    client = RiotAPI("key", rate_limits=[])
    urls = []

    async def not_found(url, params=None):
        urls.append(url)
        raise RiotAPIError(404, "Data not found")

    monkeypatch.setattr(client, "_request", not_found)
    assert await client.get_active_game("euw1", "p-1") is None
    assert urls == ["https://euw1.api.riotgames.com/lol/spectator/v5/active-games/by-summoner/p-1"]

    async def server_error(url, params=None):
        raise RiotAPIError(503, "down")

    monkeypatch.setattr(client, "_request", server_error)
    with pytest.raises(RiotAPIError):
        await client.get_active_game("euw1", "p-1")


def test_partie_en_cours_depuis_l_api() -> None:
    game = LiveGame.from_api({**make_live_game(7, [(PA, AHRI, 100)]), "gameStartTime": 0})
    assert game.game_id == 7 and game.queue_id == 420 and game.started_at is None
    assert game.participant(PA).champion_id == AHRI
    assert game.worth_an_alert


def test_texte_de_serie_traduit() -> None:
    from embeds.cards import streak_text

    assert streak_text(4, "fr") == "4 victoires d'affilée"
    assert streak_text(-3, "en") == "3-game losing streak"
    assert streak_text(2, "fr") is None and streak_text(-2, "en") is None


async def test_alerte_coupee_par_le_serveur(tracked_bot, tracking, riot, channel, db) -> None:
    db.set_option(GUILD_ID, "live_alerts", False)
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    assert channel.sent == []

    # Réactivée pendant la partie : seule la suivante est annoncée.
    db.set_option(GUILD_ID, "live_alerts", True)
    await tracking.run_cycle()
    assert channel.sent == []
    riot.live_games[PA] = make_live_game(2, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    assert len(channel.sent) == 1


async def test_alerte_coupee_sur_un_seul_serveur(tracked_bot, tracking, riot, channel, channel_2, db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.set_channel(GUILD_2, CHANNEL_2)
    db.set_option(GUILD_ID, "live_alerts", False)
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    assert channel.sent == [] and len(channel_2.sent) == 1


async def test_alerte_de_fin_gardee_quand_celle_du_debut_est_coupee(
    tracked_bot, tracking, riot, channel, db
) -> None:
    db.set_option(GUILD_ID, "live_alerts", False)
    await tracking.run_cycle()  # état initial
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    riot.live_games = {}
    riot.match_ids[PA] = ["EUW1_400", "EUW1_100"]
    await tracking.run_cycle()
    (alert,) = channel.sent
    assert "Victoire" in embeds_of(alert)[0].description


# ── L'alerte de fin répond à celle de début ─────────────────
async def _play(tracking, riot, game_id: int = 200) -> None:
    """Alice lance la partie `game_id`, puis la termine."""
    await tracking.run_cycle()  # premier passage : point de départ
    riot.live_games[PA] = make_live_game(game_id, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    riot.live_games.clear()
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]


async def test_alerte_de_fin_en_reponse_au_debut(tracked_bot, tracking, riot, channel) -> None:
    await _play(tracking, riot)
    await TrackingCog(tracked_bot).run_cycle()  # même après un redémarrage
    start, end = channel.sent[:2]
    assert files_of(start) == ["live.png"] and files_of(end) == ["match_0.png"]
    assert "reference" not in start
    reference = end["reference"]
    assert (reference.message_id, reference.channel_id) == (CHANNEL_ID * 1000 + 1, CHANNEL_ID)
    assert reference.fail_if_not_exists is False  # alerte supprimée : celle de fin part quand même


async def test_pas_de_reponse_a_une_autre_partie(tracked_bot, tracking, riot, channel) -> None:
    await _play(tracking, riot, game_id=199)
    await tracking.run_cycle()
    assert files_of(channel.sent[1]) == ["match_0.png"] and "reference" not in channel.sent[1]


async def test_pas_de_reponse_dans_un_autre_salon(tracked_bot, tracking, riot, channel, db) -> None:
    await _play(tracking, riot)
    channel.id = CHANNEL_2  # le salon d'alerte a changé pendant la partie
    await tracking.run_cycle()
    assert files_of(channel.sent[1]) == ["match_0.png"] and "reference" not in channel.sent[1]


def test_anciennes_alertes_de_debut_oubliees(db) -> None:
    db.save_live_alert(GUILD_ID, 1, CHANNEL_ID, 10)
    with db.conn:
        db.conn.execute("UPDATE live_alerts SET sent_at = sent_at - 2 * 86400")
    db.save_live_alert(GUILD_ID, 2, CHANNEL_ID, 20)
    assert db.live_alert(GUILD_ID, 1, CHANNEL_ID) is None
    assert db.live_alert(GUILD_ID, 2, CHANNEL_ID) == 20


# ── Phrase selon le moment ──────────────────────────────────
HOUR = 3600


@pytest.mark.parametrize(
    ("pause", "streak", "moments"),
    [
        (10 * 60, 1, ["again"]),
        (10 * 60, -1, ["again"]),
        (10 * 60, -2, ["again", "losing"]),
        (10 * 60, 3, ["again", "winning"]),
        (3 * HOUR, -4, []),  # ni « première », ni « relance »
        (9 * HOUR, -4, ["first"]),
    ],
)
async def test_moment_de_la_partie(tracked_bot, tracking, db, pause, streak, moments) -> None:
    now = int(time.time())
    db.record_match_result(PA, GUILD_ID, "EUW1_100", streak > 0, now - pause)
    db.update_last_match_id(PA, GUILD_ID, "EUW1_100")
    db.update_live_game(PA, GUILD_ID, 100)
    db.update_streak(PA, GUILD_ID, streak)
    alice = db.player_by_puuid(PA, GUILD_ID)
    game = LiveGame.from_api({**make_live_game(101, [(PA, AHRI, 100)]), "gameStartTime": now * 1000})
    assert tracking._moments(alice, game, now) == moments


async def test_moment_inconnu(tracked_bot, tracking, db) -> None:
    """Sans certitude, ni « première game » ni « relance »."""
    now = int(time.time())
    game = LiveGame.from_api(make_live_game(103, [(PA, AHRI, 100)]))

    def moments() -> list[str]:
        return tracking._moments(db.player_by_puuid(PA, GUILD_ID), game, now)

    assert moments() == []  # tout juste ajouté
    db.record_match_result(PA, GUILD_ID, "EUW1_100", True, now - 9 * HOUR)
    db.update_last_match_id(PA, GUILD_ID, "EUW1_101")  # une ARAM que la base ne garde pas
    assert moments() == []
    db.update_last_match_id(PA, GUILD_ID, "EUW1_100")
    db.update_live_game(PA, GUILD_ID, 102)  # partie finie, pas encore publiée par Riot
    assert moments() == []


async def test_relance_apres_une_aram(tracked_bot, tracking, db) -> None:
    """L'ARAM compte comme une partie, mais pas dans la série : pas de « winstreak » juste après."""
    now = int(time.time())
    db.record_match_result(PA, GUILD_ID, "EUW1_100", True, now - 9 * HOUR)
    db.update_last_match_id(PA, GUILD_ID, "EUW1_101")
    db.update_streak(PA, GUILD_ID, 5)
    tracking.activity.last_game[PA] = "EUW1_101", now - 600
    game = LiveGame.from_api({**make_live_game(102, [(PA, AHRI, 100)]), "gameStartTime": now * 1000})
    assert tracking._moments(db.player_by_puuid(PA, GUILD_ID), game, now) == ["again"]


async def test_premiere_partie_puis_relance(tracked_bot, tracking, riot, channel, db, monkeypatch) -> None:
    """Le parcours complet : la partie finie est retenue, la suivante est une relance."""
    from . import conftest

    now = int(time.time())
    match = conftest.make_match("EUW1_500", [conftest.make_participant(PA, 100, True)])
    match["info"]["gameEndTimestamp"] = (now - 300) * 1000
    monkeypatch.setitem(conftest.MATCHES, "EUW1_500", match)
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_500", "EUW1_100"]
    await tracking.run_cycle()
    keys = []
    real_pick = tracked_bot.variants.pick

    def pick(scope, lang, key, **values):
        keys.append(key)
        return real_pick(scope, lang, key, **values)

    monkeypatch.setattr(tracked_bot.variants, "pick", pick)
    riot.live_games[PA] = {**make_live_game(501, [(PA, AHRI, 100)]), "gameStartTime": now * 1000}
    await tracking.run_cycle()
    assert keys == ["game_started_ranked_again"]


def test_phrase_de_debut_selon_la_partie(tracked_bot, db) -> None:
    alice, bob = db.list_players(GUILD_ID)
    alice.solo_tier, alice.solo_rank = "GOLD", "I"

    def key(players, sides=(100, 100), queue=420) -> str:
        seats = [(p.puuid, AHRI, side) for p, side in zip(players, sides, strict=False)]
        return live_key(LiveGame.from_api(make_live_game(1, seats, queue=queue)), players, ["again"])

    assert key([alice]) == "game_started_ranked_again"
    assert key([bob]) == "game_started_again"  # en placements : pas encore de LP
    assert key([alice, bob]) == "game_started_many_ranked_again"
    assert key([alice, bob], (100, 200)) == "game_started_versus"
    assert key([alice, bob], (100, 200), queue=1700) == "game_started_many_arena_again"
