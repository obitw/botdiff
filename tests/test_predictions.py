"""Pronos : votes sous l'alerte de début, points à la fin de la partie, classement."""

from __future__ import annotations

import types

import discord
import pytest

from embeds.predictions import PredictionButton, prediction_result_text, prediction_view
from i18n import VariantPicker
from models import LiveGame, Match
from predictions import SettledVote, predictable_teams, ranking, settle, winning_team

from .conftest import (
    CHANNEL_ID,
    GUILD_2,
    GUILD_ID,
    MATCHES,
    PA,
    PB,
    FakeInteraction,
    button_labels,
    buttons_of,
    invoke,
    make_live_game,
    variants_of,
)

AHRI = 103
GAME = 200  # EUW1_200 : Alice et Bob gagnent côté bleu


# ── Règles ──────────────────────────────────────────────────
def test_points() -> None:
    assert settle({1: 100, 2: 100, 3: 200}, 100) == [
        SettledVote(1, True, 1),
        SettledVote(2, True, 1),
        SettledVote(3, False, 0),
    ]
    # Avoir raison contre la majorité rapporte double, mais pas à égalité.
    assert settle({1: 100, 2: 100, 3: 200}, 200)[2] == SettledVote(3, True, 2)
    assert settle({1: 100, 2: 200}, 200)[1].points == 1


def test_classement() -> None:
    def vote(user: int, right: bool, points: int = 1) -> SettledVote:
        return SettledVote(user, right, points if right else 0)

    first, second = ranking([vote(1, True), vote(2, True), vote(1, True), vote(1, False), vote(2, True)])
    assert (first.user_id, first.points, first.right, first.total) == (
        2,
        2,
        2,
        2,
    )  # à égalité : le plus précis
    assert (second.user_id, second.best_streak, second.total) == (1, 2, 3)


def test_parties_ouvertes_aux_votes() -> None:
    game = LiveGame.from_api(make_live_game(1, [(PA, AHRI, 100), (PB, 62, 200)]))
    assert predictable_teams(game, [PA]) == {100}
    assert predictable_teams(game, [PA, PB]) == {100, 200}
    arena = LiveGame.from_api({**make_live_game(1, [(PA, AHRI, 100)], queue=1700), "gameMode": "CHERRY"})
    assert predictable_teams(arena, [PA]) == set()
    assert prediction_view(1, set()) is None


@pytest.mark.parametrize(("queue", "buttons"), [(450, 2), (2400, 0), (4310, 0)])
async def test_pas_de_vote_si_riot_cache_le_resultat(
    tracked_bot, tracking, riot, channel, queue, buttons
) -> None:
    """ARAM du chaos, League Classic : l'alerte de début part quand même, sans boutons."""
    await tracking.run_cycle()
    riot.live_games[PA] = make_live_game(GAME, [(PA, AHRI, 100)], queue=queue)
    await tracking.run_cycle()
    assert len(channel.sent) == 1
    assert len(buttons_of(channel.sent[-1])) == buttons


def test_vainqueur() -> None:
    assert winning_team(Match.from_api(MATCHES["EUW1_200"])) == 100
    assert winning_team(Match.from_api(MATCHES["EUW1_301"])) is None  # aucun gagnant connu


# ── Votes ───────────────────────────────────────────────────
@pytest.fixture
async def live(tracked_bot, tracking, riot, channel):
    """Alice vient de lancer la partie GAME ; l'alerte est postée."""
    await tracking.run_cycle()
    riot.live_games[PA] = make_live_game(GAME, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    return channel.sent[-1]


async def click(bot, message, choice: int, user_id: int, **kwargs) -> FakeInteraction:
    interaction = FakeInteraction(bot, user_id=user_id, **kwargs)
    await buttons_of(message)[choice].callback(interaction)
    return interaction


def finish(riot) -> None:
    riot.live_games.clear()
    riot.match_ids[PA] = [f"EUW1_{GAME}", "EUW1_100"]


async def test_boutons_sous_l_alerte(live) -> None:
    assert button_labels(live) == ["Win", "Lose"]
    assert [b.custom_id for b in buttons_of(live)] == [f"prono:{GAME}:100:win", f"prono:{GAME}:200:lose"]


async def test_equipes_opposees(tracked_bot, tracking, riot, channel) -> None:
    game = make_live_game(1, [(PA, AHRI, 100), (PB, 62, 200)])
    riot.live_games = {PA: game, PB: game}
    await tracking.run_cycle()
    assert button_labels(channel.sent[0]) == ["Bleus", "Rouges"]


async def test_vote_compte_sur_les_boutons(tracked_bot, live) -> None:
    gallery = next(i for i in live["view"].walk_children() if isinstance(i, discord.ui.MediaGallery))
    gallery.items[0].media = "https://cdn.discordapp.com/attachments/1/2/live.png?ex=abc"  # vu par Discord
    it = await click(tracked_bot, live, 0, 1)
    assert it.sent[0]["content"] == "🔮 C'est noté : **Win**."
    assert it.sent[0]["ephemeral"] is True
    assert len(it.edited) == 1 and button_labels(live) == ["Win · 1", "Lose"]
    assert gallery.items[0].media.url == "attachment://live.png"

    await click(tracked_bot, live, 1, 2)
    await click(tracked_bot, live, 1, 3)
    assert button_labels(live) == ["Win · 1", "Lose · 2"]


async def test_un_seul_vote_par_membre(tracked_bot, live, db) -> None:
    await click(tracked_bot, live, 0, 1)
    it = await click(tracked_bot, live, 1, 1)
    assert it.sent[0]["content"] == "T'as déjà voté. Assume." and it.edited == []
    assert db.prediction_counts(GUILD_ID, GAME) == {100: 1}


async def test_pas_de_vote_sur_sa_propre_partie(tracked_bot, live, db) -> None:
    db.link_discord(PA, GUILD_ID, 7)
    db.link_discord(PB, GUILD_ID, 8)
    assert (await click(tracked_bot, live, 1, 7)).sent[0]["content"].startswith("C'est ta game")
    assert "noté" in (await click(tracked_bot, live, 1, 8)).sent[0]["content"]


async def test_vote_garde_si_le_compteur_ne_s_affiche_pas(tracked_bot, live, db) -> None:
    it = FakeInteraction(tracked_bot, user_id=1)
    it.edit_error = discord.HTTPException(types.SimpleNamespace(status=400, reason="Bad Request"), "x")
    await buttons_of(live)[0].callback(it)
    assert "noté" in it.sent[0]["content"]
    assert db.prediction_counts(GUILD_ID, GAME) == {100: 1}


async def test_bouton_apres_redemarrage(tracked_bot, live) -> None:
    custom_id = buttons_of(live)[1].custom_id
    match = PredictionButton.__discord_ui_compiled_template__.fullmatch(custom_id)
    button = await PredictionButton.from_custom_id(None, None, match)
    assert (button.game_id, button.team_id, button.choice) == (GAME, 200, "lose")


# ── Fin de partie ───────────────────────────────────────────
async def test_resultat_dans_l_alerte_de_fin(tracked_bot, tracking, riot, channel, live) -> None:
    await click(tracked_bot, live, 0, 1)
    await click(tracked_bot, live, 1, 2)
    await click(tracked_bot, live, 1, 3)
    finish(riot)
    await tracking.run_cycle()
    end = next(m for m in channel.sent if "✅" in (m["content"] or ""))
    right, wrong = (line.split(" · ") for line in end["content"].split("\n")[-2:])
    assert right[0] == "✅ <@1> (+2)" and right[1] in variants_of("prediction_win_upset")
    assert wrong[0] == "🤡 <@2>, <@3>"
    assert wrong[1] in variants_of("prediction_lose_wrong")
    assert end["allowed_mentions"].users is False  # personne n'est notifié

    late = await click(tracked_bot, live, 0, 4)
    assert late.sent[0]["content"] == "Trop tard, les votes sont fermés."


async def test_votes_faits_apres_la_fin_effaces(db) -> None:
    db.save_live_alert(GUILD_ID, 5, CHANNEL_ID, 1)
    db.add_prediction(GUILD_ID, 5, 1, 100)
    db.add_prediction(GUILD_ID, 5, 2, 100)
    db.conn.execute("UPDATE predictions SET voted_at=1000 WHERE user_id=1")
    db.conn.execute("UPDATE predictions SET voted_at=2000 WHERE user_id=2")
    assert db.settle_predictions(GUILD_ID, 5, 100, 1500) == [SettledVote(1, True, 1)]
    assert db.prediction_counts(GUILD_ID, 5) == {100: 1}
    # Une seconde alerte pour la même partie ne redonne pas de points et ne rouvre pas les votes.
    assert db.settle_predictions(GUILD_ID, 5, 100, 1500) == []
    db.save_live_alert(GUILD_ID, 5, CHANNEL_ID, 2)
    assert not db.predictions_open(GUILD_ID, 5)


async def test_remake_annule_les_pronos(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()
    db.save_live_alert(GUILD_ID, 250, CHANNEL_ID, 1)
    db.add_prediction(GUILD_ID, 250, 1, 100)
    riot.match_ids[PB] = ["EUW1_250", "EUW1_100"]
    await tracking.run_cycle()
    assert db.prediction_counts(GUILD_ID, 250) == {} and not db.predictions_open(GUILD_ID, 250)


async def test_un_serveur_ne_voit_pas_les_votes_d_un_autre(db) -> None:
    db.add_prediction(GUILD_ID, 5, 1, 100)
    db.add_prediction(GUILD_2, 5, 1, 200)
    db.settle_predictions(GUILD_ID, 5, 100, None)
    assert db.settled_predictions(GUILD_ID) == [SettledVote(1, True, 1)]
    assert db.settled_predictions(GUILD_2) == []


async def test_pronos_coupes(tracked_bot, tracking, riot, channel, db) -> None:
    db.set_option(GUILD_ID, "predictions", False)
    riot.live_games[PA] = make_live_game(1, [(PA, AHRI, 100)])
    await tracking.run_cycle()
    assert len(channel.sent) == 1 and buttons_of(channel.sent[0]) == []


def test_beaucoup_de_votants() -> None:
    assert "<@9>, +3 (+1) · " in result_text([SettledVote(i, True, 1) for i in range(13)], 100, {100})
    assert result_text([], 100, {100}) == ""


def result_text(votes: list[SettledVote], winner: int, teams: set[int], lang: str = "fr") -> str:
    return prediction_result_text(votes, winner, teams, VariantPicker(), GUILD_ID, lang)


@pytest.mark.parametrize(
    "right, winner, teams, line, key",
    [
        (True, 100, {100}, "✅ <@1> (+1)", "prediction_win_right"),
        (False, 200, {100}, "🤡 <@1>", "prediction_win_wrong"),
        (True, 100, {200}, "✅ <@1> (+1)", "prediction_lose_right"),
        (False, 200, {200}, "🤡 <@1>", "prediction_lose_wrong"),
        (True, 100, {100}, "✅ <@1> (+2)", "prediction_win_upset"),
        (True, 200, {100}, "✅ <@1> (+2)", "prediction_lose_upset"),
        (True, 200, {100, 200}, "✅ <@1> (+1)", "prediction_side_right"),
        (False, 200, {100, 200}, "🤡 <@1>", "prediction_side_wrong"),
    ],
)
def test_la_phrase_depend_du_vote(right, winner, teams, line, key) -> None:
    upset = key.endswith("upset")
    votes = [SettledVote(1, right, 2 if upset else int(right))]
    votes += [SettledVote(user, False, 0) for user in (2, 3) if upset]
    found = next(text for text in result_text(votes, winner, teams).split("\n") if "<@1>" in text)
    vote, comment = found.split(" · ")
    assert vote == line and comment in variants_of(key)


async def test_commande_pronos(bot, cmds, db) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.pronos, it)
    assert it.sent[0]["embed"].description.startswith("Aucun prono terminé.")

    db.add_prediction(GUILD_ID, 5, 1, 100)
    db.settle_predictions(GUILD_ID, 5, 100, None)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.pronos, it)
    assert it.sent[0]["embed"].description == "**1.** <@1> · **1** pts · 1/1 (100 %) · meilleure série : 1"
