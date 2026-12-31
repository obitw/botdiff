"""Tests des objectifs de rang : calcul de progression, commandes, alertes et point quotidien."""

from __future__ import annotations

import random
import string
import time
from datetime import date, datetime

import pytest
from discord import app_commands

from goals import (
    Goal,
    GoalStatus,
    State,
    evaluate,
    parse_deadline,
    set_comment_key,
    target_label,
    total_lp,
)
from i18n import MESSAGE_VARIANTS, VariantPicker
from leaderboard import TIMEZONE
from ranks import Rank

from .conftest import (
    GUILD_2,
    GUILD_ID,
    OTHER_USER_ID,
    PA,
    PB,
    USER_ID,
    FakeInteraction,
    embeds_of,
    files_of,
    invoke,
    variants_of,
)

OTHER_GUILD = GUILD_2

NOW = datetime(2026, 12, 3, 19, 0, tzinfo=TIMEZONE)
GOLD_II_40 = 3 * 400 + 2 * 100 + 40  # 1440
PLAT_IV = 4 * 400  # 1600


def make_goal(**overrides) -> Goal:
    fields = dict(
        puuid=PA,
        guild_id=GUILD_ID,
        target_tier="PLATINUM",
        target_division="IV",
        start_lp=GOLD_II_40,
        last_lp=GOLD_II_40,
        deadline=None,
        created_at=int(NOW.timestamp()),
        last_played_at=int(NOW.timestamp()),
    )
    fields.update(overrides)
    return Goal(**fields)


def one_of(key: str, lang: str = "fr", **params) -> set[str]:
    """Toutes les formulations possibles d'un message (elles tournent d'un jour à l'autre)."""
    return variants_of(key, lang, **params)


def action(value: str) -> app_commands.Choice[str]:
    return app_commands.Choice(name=value, value=value)


def choice(value: str) -> app_commands.Choice[str]:
    return app_commands.Choice(name=value.title(), value=value)


# ── Calculs ─────────────────────────────────────────────────
def test_lp_cumules_et_libelles() -> None:
    assert total_lp(Rank("GOLD", "II", 40)) == GOLD_II_40
    assert total_lp(Rank("GOLD", "II", None)) == GOLD_II_40 - 40  # LP inconnus : 0
    assert total_lp(Rank("MASTER", "I", 120)) == 7 * 400 + 120
    assert total_lp(None) is None
    assert make_goal().target_lp == PLAT_IV
    assert target_label("MASTER", "I", "fr") == "Maître"
    assert target_label("PLATINUM", "IV", "fr") == "Platine IV"


@pytest.mark.parametrize(
    ("current", "state", "remaining"),
    [
        (None, State.UNRANKED, None),
        (Rank("PLATINUM", "IV", 0), State.REACHED, 0),
        (Rank("EMERALD", "II", 10), State.REACHED, 0),
        (Rank("SILVER", "I", 80), State.BELOW_START, 1600 - (2 * 400 + 300 + 80)),
        (Rank("GOLD", "I", 50), State.CLOSE, 50),
        (Rank("GOLD", "II", 40), State.FAR, 160),
    ],
)
def test_etats(current, state, remaining) -> None:
    progress = evaluate(make_goal(), current, NOW)
    assert progress.state is state
    assert progress.remaining_lp == remaining


def test_progression_et_en_bonne_voie() -> None:
    # Départ Silver II 0 LP (1000), objectif Platinum IV (1600), actuellement Gold III 50 (1350).
    goal = make_goal(start_lp=1000, last_lp=1400)
    progress = evaluate(goal, Rank("GOLD", "III", 50), NOW)
    assert progress.state is State.ON_TRACK
    assert progress.percent == pytest.approx(350 / 600)
    assert progress.daily_delta == -50  # a perdu des LP depuis le dernier point
    assert progress.wins_needed == 13  # 250 LP à ~20 LP par victoire


def test_inactivite_et_date_limite() -> None:
    goal = make_goal(last_played_at=int(NOW.timestamp()) - 4 * 86_400, deadline=date(2026, 12, 8))
    progress = evaluate(goal, Rank("GOLD", "II", 40), NOW)
    assert progress.inactive_days == 4
    assert progress.days_left == 5


def test_objectif_fixe_non_classe_part_du_premier_rang() -> None:
    progress = evaluate(make_goal(start_lp=None, last_lp=None), Rank("GOLD", "II", 40), NOW)
    assert progress.percent == 0
    assert progress.daily_delta is None


def test_dates_limites() -> None:
    today = date(2026, 12, 3)
    assert parse_deadline("31/12", today) == date(2026, 12, 31)
    assert parse_deadline("15/01", today) == date(2027, 1, 15)  # déjà passé cette année
    assert parse_deadline("31/12/2026", today) == date(2026, 12, 31)
    assert parse_deadline("31/12/26", today) == date(2026, 12, 31)
    assert parse_deadline("2027-03-01", today) == date(2027, 3, 1)
    for bad in ("demain", "32/12/2026", "12", ""):
        with pytest.raises(ValueError):
            parse_deadline(bad, today)


@pytest.mark.parametrize(
    ("current", "target", "days_left", "key"),
    [
        (1550, PLAT_IV, None, "goal_set_easy"),  # Gold I 50 → Platinum IV : 50 LP
        (1440, PLAT_IV + 100, None, "goal_set_reasonable"),  # 260 LP
        (1000, PLAT_IV, None, "goal_set_ambitious"),  # 600 LP
        (1000, 2400, None, "goal_set_hopeful"),  # Silver II → Diamond IV : 1400 LP
        (800, 2600, None, "goal_set_crazy"),  # Silver IV → Diamond II : 1800 LP
        (0, 2800, None, "goal_set_delusional"),  # Iron IV → Master
        (None, 1200, None, "goal_set_unranked"),  # non classé → Gold IV
        (None, 2400, None, "goal_set_unranked_crazy"),  # non classé → Diamond IV
        (None, 2800, None, "goal_set_unranked_crazy"),  # non classé → Master : t'es fou
        (1200, PLAT_IV, 1, "goal_set_rush"),  # 20 victoires en 1 jour
        (1200, PLAT_IV, 5, "goal_set_reasonable"),  # 20 victoires en 5 jours : jouable
    ],
)
def test_reaction_selon_la_distance(current, target, days_left, key) -> None:
    assert set_comment_key(current, target, days_left) == key


# ── Base de données ─────────────────────────────────────────
def test_stockage_des_objectifs(db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.add_player("Bob", "EUW", PB, GUILD_ID)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", GOLD_II_40, "2026-12-31", 1000)
    db.set_goal(PB, GUILD_ID, "GOLD", "IV", None, None, 1000)

    goal = Goal.from_row(db.get_goal(PA, GUILD_ID))
    assert (goal.target_tier, goal.start_lp, goal.last_lp) == ("PLATINUM", GOLD_II_40, GOLD_II_40)
    assert goal.deadline == date(2026, 12, 31)
    assert goal.status == GoalStatus.ACTIVE and goal.close_alert_sent is False
    assert [r["puuid"] for r in db.list_goals(GUILD_ID)] == [PA, PB]

    db.update_goal(PA, GUILD_ID, status=GoalStatus.ACHIEVED, close_alert_sent=1)
    assert Goal.from_row(db.get_goal(PA, GUILD_ID)).close_alert_sent is True
    with pytest.raises(ValueError):
        db.update_goal(PA, GUILD_ID, target_tier="IRON")

    # Un nouvel objectif remplace l'ancien et repart de zéro.
    db.set_goal(PA, GUILD_ID, "EMERALD", "IV", PLAT_IV, None, 2000)
    goal = Goal.from_row(db.get_goal(PA, GUILD_ID))
    assert (goal.target_tier, goal.status, goal.close_alert_sent) == ("EMERALD", GoalStatus.ACTIVE, False)

    db.remove_player("bob", "euw", GUILD_ID)
    assert db.get_goal(PB, GUILD_ID) is None
    assert db.delete_goal(PA, GUILD_ID) is True
    assert db.delete_goal(PA, GUILD_ID) is False


# ── /goal set ───────────────────────────────────────────────
async def test_goal_set_sans_compte_lie(tracked_bot, cmds) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), choice("PLATINUM"), None, None, None, None)
    assert (
        it.sent[0]["content"]
        == "❌ Pour fixer un objectif, lie d'abord ton compte : `/add` avec ton pseudo, puis « C'est mon compte »."
    )
    assert it.sent[0]["ephemeral"] is True


async def test_goal_set(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)  # Alice : Gold I 50 LP chez Riot
    it = FakeInteraction(tracked_bot)
    await invoke(
        cmds, cmds.goal, it, action("set"), choice("PLATINUM"), choice("III"), "31/12/2099", None, None
    )

    first, comment = it.sent[0]["content"].split("\n")
    assert first == "🎯 **Alice#EUW** vise **Platine III** avant le 31 décembre."
    # 150 LP à faire : objectif raisonnable.
    assert comment in one_of(
        "goal_set_reasonable", target="Platine III", wins="8 victoires", current="Or I 50 LP", days="1 jour"
    )
    goal = Goal.from_row(db.get_goal(PA, GUILD_ID))
    assert (goal.target_tier, goal.target_division) == ("PLATINUM", "III")
    assert goal.start_lp == 3 * 400 + 300 + 50
    assert goal.deadline == date(2099, 12, 31)


async def test_goal_set_sans_rang(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), None, None, None, None, None)
    assert "Précise le rang visé" in it.sent[0]["content"]
    assert db.get_goal(PA, GUILD_ID) is None


async def test_goal_set_master_sans_division(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), choice("MASTER"), choice("III"), None, None, None)
    assert "**Maître**" in it.sent[0]["content"]
    assert Goal.from_row(db.get_goal(PA, GUILD_ID)).target_division == "I"


async def test_goal_set_deja_atteint(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), choice("SILVER"), None, None, None, None)
    assert it.sent[0]["content"] == "❌ **Alice#EUW** est déjà **Or I 50 LP** : vise plus haut qu'Argent IV."
    assert db.get_goal(PA, GUILD_ID) is None


async def test_goal_set_dates_invalides(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    for text, error in (("n'importe quand", "Date invalide"), ("01/01/2020", "aujourd'hui ou plus tard")):
        it = FakeInteraction(tracked_bot)
        await invoke(cmds, cmds.goal, it, action("set"), choice("PLATINUM"), None, text, None, None)
        assert error in it.sent[0]["content"]
    assert db.get_goal(PA, GUILD_ID) is None


async def test_goal_set_non_classe(tracked_bot, cmds, db, riot, monkeypatch) -> None:
    async def unranked(platform, puuid):
        return []

    monkeypatch.setattr(riot, "get_league_entries_by_puuid", unranked)
    db.link_discord(PA, GUILD_ID, USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), choice("GOLD"), None, None, None, None)
    assert it.sent[0]["content"].startswith("🎯 **Alice#EUW** vise **Or IV**.\n")
    assert it.sent[0]["content"].split("\n")[-1] in one_of(
        "goal_set_unranked", target="Or IV", current="Non classé", wins="60 victoires", days="1 jour"
    )

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), choice("MASTER"), None, None, None, None)
    assert it.sent[0]["content"].split("\n")[-1] in one_of(
        "goal_set_unranked_crazy", target="Maître", current="Non classé", wins="140 victoires", days="1 jour"
    )
    assert Goal.from_row(db.get_goal(PA, GUILD_ID)).start_lp is None


async def test_goal_set_pour_un_autre_compte(tracked_bot, cmds, db) -> None:
    # Compte lié à personne : refusé, même pour un admin.
    it = FakeInteraction(tracked_bot, manage_guild=True)
    await invoke(cmds, cmds.goal, it, action("set"), choice("PLATINUM"), None, None, "Bob", None)
    assert (
        it.sent[0]["content"]
        == "❌ **Bob#EUW** n'est lié à aucun membre : refais `/add` avec son pseudo pour le lier."
    )

    # Compte lié à un autre membre : réservé à ce membre ou à « Gérer le serveur ».
    db.link_discord(PB, GUILD_ID, OTHER_USER_ID)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("set"), choice("PLATINUM"), None, None, "Bob", None)
    assert "appartient à <@43>" in it.sent[0]["content"]
    assert db.get_goal(PB, GUILD_ID) is None

    it = FakeInteraction(tracked_bot, manage_guild=True)
    await invoke(cmds, cmds.goal, it, action("set"), choice("PLATINUM"), None, None, "Bob", None)
    assert db.get_goal(PB, GUILD_ID) is not None


# ── /goal show, /goals, /goal remove ────────────────────────
async def test_goal_show_et_goals(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    db.update_rank(PA, GUILD_ID, "GOLD", "II", 40)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", GOLD_II_40 - 240, None, int(time.time()))

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("show"), None, None, None, None, None)
    (embed,) = embeds_of(it.sent[0])
    header, bar = embed.description.split("\n")
    assert (header, bar) == ("**Alice#EUW** · Or II 40 LP → **Platine IV**", "`▓▓▓▓▓▓░░░░` 60%")
    # La phrase reste dans le message, au-dessus de l'image.
    assert it.sent[0]["content"] in one_of("goal_state_on_track", wins="8 victoires")

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("show"), None, None, None, "Bob", None)
    assert it.sent[0]["content"] == "❌ **Bob#EUW** n'a pas d'objectif en cours. Fixe-en un avec `/goal`."

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("all"))
    (embed,) = embeds_of(it.sent[0])
    assert embed.title == "Objectifs du serveur"
    # Liste du serveur : pas de phrase, juste la progression.
    assert embed.description.split("\n") == [header, bar]


async def test_goals_vide(tracked_bot, cmds) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("all"))
    assert "Aucun objectif" in it.sent[0]["content"]


async def test_goal_remove(tracked_bot, cmds, db) -> None:
    db.link_discord(PA, GUILD_ID, USER_ID)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", GOLD_II_40, None, 0)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.goal, it, action("remove"), None, None, None, None, None)
    assert it.sent[0]["content"].startswith("🏳️ **Alice#EUW** abandonne son objectif **Platine IV**")
    assert db.get_goal(PA, GUILD_ID) is None


# ── Alertes immédiates après une classée ────────────────────
async def test_objectif_atteint_apres_une_classee(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()  # Alice : Gold I 50 LP
    db.link_discord(PA, GUILD_ID, USER_ID)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", 1550, None, 0)
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.ranks[PA] = ("PLATINUM", "IV")

    await tracking.run_cycle()

    _, goal_alert = channel.sent  # la partie, puis l'objectif : pas de montée de rang en double
    assert goal_alert["content"] in one_of(
        "goal_reached_alert", who="<@42>", player="Alice#EUW", target="Platine IV"
    )
    assert goal_alert["allowed_mentions"].users is True
    assert files_of(goal_alert) == ["goal_reached.webp"]
    goal = Goal.from_row(db.get_goal(PA, GUILD_ID))
    assert goal.status == GoalStatus.ACHIEVED and goal.achieved_at is not None


@pytest.mark.parametrize(
    "target, status, alerts",
    [
        (("GOLD", "I"), GoalStatus.ACTIVE, ["rank_change.webp", "goal_reached.webp"]),  # dépassé : les deux
        (("DIAMOND", "IV"), GoalStatus.ACTIVE, ["rank_change.webp"]),  # pas encore atteint
        (("PLATINUM", "IV"), GoalStatus.ACHIEVED, ["rank_change.webp"]),  # déjà fêté
    ],
)
async def test_montee_de_rang_gardee(
    tracked_bot, tracking, riot, db, channel, target, status, alerts
) -> None:
    riot.ranks[PA] = ("GOLD", "II")
    await tracking.run_cycle()
    db.set_goal(PA, GUILD_ID, *target, 1450, None, 0)
    db.update_goal(PA, GUILD_ID, status=status)
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.ranks[PA] = ("PLATINUM", "IV")
    await tracking.run_cycle()
    assert [files_of(message)[0] for message in channel.sent[1:]] == alerts


async def test_alerte_tout_proche_une_seule_fois(tracked_bot, tracking, riot, db, channel) -> None:
    await tracking.run_cycle()
    db.link_discord(PA, GUILD_ID, USER_ID)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", 1000, None, 0)  # Alice reste Gold I 50 : 50 LP restants
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]

    await tracking.run_cycle()
    close_alerts = one_of(
        "goal_close_alert", who="<@42>", player="Alice#EUW", remaining=50, target="Platine IV"
    )
    assert channel.sent[-1]["content"] in close_alerts

    sent = len(channel.sent)
    riot.match_ids[PA] = ["EUW1_400", "EUW1_200", "EUW1_100"]  # ARAM : pas de vérification
    await tracking.run_cycle()
    assert not any(m["content"] in close_alerts for m in channel.sent[sent:])
    goal = Goal.from_row(db.get_goal(PA, GUILD_ID))
    assert goal.close_alert_sent is True and goal.status == GoalStatus.ACTIVE
    assert goal.last_played_at > 0  # dernière classée enregistrée


async def test_depart_fixe_a_la_premiere_classee(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()
    db.set_goal(PA, GUILD_ID, "DIAMOND", "IV", None, None, 0)  # fixé en étant non classé
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]

    await tracking.run_cycle()

    assert Goal.from_row(db.get_goal(PA, GUILD_ID)).start_lp == 1550


# ── Point quotidien ─────────────────────────────────────────
async def test_point_quotidien(tracked_bot, tracking, db, channel) -> None:
    now = int(NOW.timestamp())
    db.update_rank(PA, GUILD_ID, "GOLD", "I", 85)
    db.update_rank(PB, GUILD_ID, "BRONZE", "I", 20)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", 1440, "2026-12-08", now)
    db.update_goal(PA, GUILD_ID, last_lp=1540)
    # Bob visait Gold en partant de Silver II… et retombe en Bronze.
    db.set_goal(PB, GUILD_ID, "GOLD", "IV", 1000, None, now - 5 * 86_400)
    db.update_goal(PB, GUILD_ID, last_played_at=now - 5 * 86_400)

    await tracking.post_goal_reminders(now=NOW)

    (message,) = channel.sent
    assert message["allowed_mentions"].users is False  # le point quotidien ne notifie personne
    (embed,) = embeds_of(message)
    assert embed.title == "Objectifs du jour"
    alice, bob = embed.description.split("\n\n")
    header, details = alice.split("\n")
    alice_says, bob_says = message["content"].split("\n")  # une seule phrase chacun
    assert header == "**Alice#EUW** · Or I 85 LP → **Platine IV**"
    assert details == "`▓▓▓▓▓▓▓▓▓░` 91% · +45 LP depuis hier · J-5"
    assert alice_says.removeprefix("**Alice#EUW** · ") in one_of(
        "goal_state_close", remaining=15, wins="1 victoire"
    )
    header, details = bob.split("\n")
    assert header == "**Bob#EUW** · Bronze I 20 LP → **Or IV**"
    assert details == "`░░░░░░░░░░` -140% · −280 LP depuis hier"
    # Inactif et retombé sous son départ : une seule phrase quand même.
    assert bob_says.removeprefix("**Bob#EUW** · ") in one_of("goal_inactive", days=5, target="Or IV")
    # Les LP du jour servent de référence pour demain.
    assert Goal.from_row(db.get_goal(PA, GUILD_ID)).last_lp == 1585
    assert Goal.from_row(db.get_goal(PB, GUILD_ID)).last_lp == 720


async def test_point_quotidien_date_depassee(tracked_bot, tracking, db, channel) -> None:
    db.update_rank(PA, GUILD_ID, "GOLD", "II", 40)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", 1440, "2026-12-02", 0)

    await tracking.post_goal_reminders(now=NOW)

    (embed,) = embeds_of(channel.sent[0])
    assert embed.description.split("\n")[-1] in one_of("goal_state_failed", target="Platine IV")
    assert Goal.from_row(db.get_goal(PA, GUILD_ID)).status == GoalStatus.FAILED

    await tracking.post_goal_reminders(now=NOW)  # plus d'objectif en cours : rien
    assert len(channel.sent) == 1


async def test_point_quotidien_sans_objectif(tracked_bot, tracking, channel) -> None:
    await tracking.post_goal_reminders(now=NOW)
    assert channel.sent == []


# ── Variété des messages ────────────────────────────────────
def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_tirage_sans_repetition_recente() -> None:
    picker = VariantPicker(random.Random(1))
    key, count = "goal_state_on_track", len(MESSAGE_VARIANTS["goal_state_on_track"]["fr"])
    indexes = [picker.index(GUILD_ID, "fr", key) for _ in range(5000)]
    window = count // 2 + 1
    # Jamais une formulation reprise parmi les dernières (la moitié de la liste).
    for i in range(len(indexes) - window + 1):
        assert len(set(indexes[i : i + window])) == window
    assert set(indexes) == set(range(count))  # toutes finissent par sortir
    assert indexes[:20] != [indexes[0]] * 20  # et pas dans un ordre figé
    assert len({tuple(indexes[i : i + count]) for i in range(0, 10 * count, count)}) > 1


def test_historique_par_serveur() -> None:
    picker = VariantPicker(random.Random(2))
    picker.index(GUILD_ID, "fr", "goal_state_far")
    # Un autre serveur n'est pas gêné par l'historique du premier : toutes les phrases restent possibles.
    seen = {
        VariantPicker(random.Random(seed)).index(OTHER_GUILD, "fr", "goal_state_far") for seed in range(3000)
    }
    assert len(seen) == len(MESSAGE_VARIANTS["goal_state_far"]["fr"])


async def test_deux_objectifs_fixes_a_la_suite_ont_des_commentaires_differents(tracked_bot, cmds, db) -> None:
    # Alice (Gold I 50) vise Platinum III, Bob (Silver II 50) vise Gold III : 150 et 250 LP, « raisonnable ».
    db.link_discord(PA, GUILD_ID, USER_ID)
    db.link_discord(PB, GUILD_ID, OTHER_USER_ID)
    comments = []
    for user, tier, division in ((USER_ID, "PLATINUM", "III"), (OTHER_USER_ID, "GOLD", "III")):
        it = FakeInteraction(tracked_bot, user_id=user)
        await invoke(cmds, cmds.goal, it, action("set"), choice(tier), choice(division), None, None, None)
        comments.append(it.sent[0]["content"].split("\n")[-1])
    alice, bob = comments
    params = {"current": "", "days": 1}
    alice_n = _variant_number(
        alice, "goal_set_reasonable", target="Platine III", wins="8 victoires", **params
    )
    bob_n = _variant_number(bob, "goal_set_reasonable", target="Or III", wins="13 victoires", **params)
    # Même niveau, mais pas la même formulation : le bot ne reprend pas la phrase qu'il vient d'utiliser.
    assert alice_n != bob_n


async def test_point_quotidien_phrases_differentes_pour_le_meme_etat(
    tracked_bot, tracking, db, channel
) -> None:
    now = int(NOW.timestamp())
    db.update_rank(PA, GUILD_ID, "GOLD", "II", 40)
    db.update_rank(PB, GUILD_ID, "GOLD", "II", 40)
    db.set_goal(PA, GUILD_ID, "PLATINUM", "IV", 1440, None, now)
    db.set_goal(PB, GUILD_ID, "PLATINUM", "IV", 1440, None, now)

    await tracking.post_goal_reminders(now=NOW)

    says = [line.split(" · ", 1) for line in channel.sent[0]["content"].split("\n")]
    assert {name for name, _ in says} == {"**Alice#EUW**", "**Bob#EUW**"}
    alice_state, bob_state = (phrase for _, phrase in says)
    assert {alice_state, bob_state} <= one_of("goal_state_far", wins="8 victoires")
    assert alice_state != bob_state


def _variant_number(text: str, key: str, **params) -> int:
    """Numéro de la formulation de `key` qui a produit `text`."""
    matches = [
        i for i, template in enumerate(MESSAGE_VARIANTS[key]["fr"]) if template.format(**params) == text
    ]
    assert len(matches) == 1, text
    return matches[0]
