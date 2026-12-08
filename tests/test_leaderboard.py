"""Tests du classement hebdomadaire (semaines, tri, stockage, commande, récap du lundi)."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime

from discord import app_commands

from database import Database, GameStats, PlayedGame, PlayerResults
from embeds.leaderboard import build_awards_embed, build_leaderboard_embed
from leaderboard import (
    TIMEZONE,
    Week,
    compute_awards,
    counts_for_leaderboard,
    rank_by_games,
    rank_by_wins,
)
from models import Match

from .conftest import (
    CHANNEL_2,
    GUILD_2,
    GUILD_ID,
    PA,
    PB,
    FakeInteraction,
    embeds_of,
    invoke,
    make_match,
    make_participant,
)


def paris(*args: int) -> datetime:
    return datetime(*args, tzinfo=TIMEZONE)


def ts(*args: int) -> int:
    return int(paris(*args).timestamp())


def result(name: str, games: int, wins: int) -> PlayerResults:
    return PlayerResults(name, "EUW", f"puuid-{name}", games, wins)


# ── Semaines ────────────────────────────────────────────────
def test_semaine_du_lundi_au_dimanche() -> None:
    week = Week.containing(paris(2026, 12, 2, 15, 0))
    assert week.monday == date(2026, 11, 30)
    assert week.sunday == date(2026, 12, 6)
    assert week.start == ts(2026, 11, 30, 0, 0)
    assert week.end == ts(2026, 12, 7, 0, 0)
    assert Week.containing(paris(2026, 12, 2), weeks_ago=1).monday == date(2026, 11, 23)


def test_semaine_selon_le_fuseau_du_bot() -> None:
    # Lundi 0 h 30 à Paris = dimanche 23 h 30 UTC : c'est déjà la nouvelle semaine.
    utc = paris(2026, 12, 7, 0, 30).astimezone(UTC)
    assert Week.containing(utc).monday == date(2026, 12, 7)
    assert Week.containing(paris(2026, 12, 6, 23, 59)).monday == date(2026, 11, 30)


def test_semaine_du_changement_d_heure() -> None:
    week = Week.containing(paris(2026, 3, 25))  # passage à l'heure d'été le 29 mars
    assert week.end - week.start == 167 * 3600


# ── Tri ─────────────────────────────────────────────────────
def test_tri_par_parties_puis_victoires() -> None:
    results = [result("Bob", 5, 1), result("Alice", 5, 3), result("Chloé", 8, 0)]
    assert [r.riot_id for r in rank_by_games(results)] == ["Chloé", "Alice", "Bob"]


def test_tri_par_victoires_puis_taux() -> None:
    results = [result("Bob", 10, 4), result("Alice", 5, 4), result("Chloé", 8, 0), result("Dan", 3, 5)]
    # Chloé n'a aucune victoire : absente du classement des victoires.
    assert [r.riot_id for r in rank_by_wins(results)] == ["Dan", "Alice", "Bob"]


# ── Stockage ────────────────────────────────────────────────
def test_resultats_de_la_semaine(db: Database) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.add_player("Bob", "EUW", PB, GUILD_ID)
    db.add_player("Alice", "EUW", PA, GUILD_2)
    week = Week.containing(paris(2026, 12, 2))
    db.record_match_result(PA, GUILD_ID, "EUW1_1", True, ts(2026, 11, 30, 0, 0))
    db.record_match_result(PA, GUILD_ID, "EUW1_1", True, ts(2026, 11, 30, 0, 0))  # doublon ignoré
    db.record_match_result(PA, GUILD_ID, "EUW1_2", False, ts(2026, 12, 6, 23, 59))
    db.record_match_result(PA, GUILD_ID, "EUW1_3", True, ts(2026, 12, 7, 0, 0))  # semaine suivante
    db.record_match_result(PA, GUILD_2, "EUW1_4", True, ts(2026, 12, 1, 12, 0))  # autre serveur
    db.record_match_result("inconnu", GUILD_ID, "EUW1_5", True, ts(2026, 12, 1, 12, 0))  # non suivi

    (alice,) = db.results_between(GUILD_ID, week.start, week.end)
    assert (alice.riot_id, alice.games, alice.wins, alice.losses) == ("Alice", 2, 1, 1)
    assert alice.winrate == 0.5


def test_retirer_un_joueur_efface_ses_resultats(db: Database) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.add_player("Alice", "EUW", PA, GUILD_2)
    now = int(time.time())
    db.record_match_result(PA, GUILD_ID, "EUW1_1", True, now)
    db.record_match_result(PA, GUILD_2, "EUW1_1", True, now)

    db.remove_player("alice", "euw", GUILD_ID)
    db.add_player("Alice", "EUW", PA, GUILD_ID)

    assert db.results_between(GUILD_ID, 0, now + 1) == []
    assert len(db.results_between(GUILD_2, 0, now + 1)) == 1


# ── Horodatage des matchs ───────────────────────────────────
def test_fin_de_partie_depuis_l_api() -> None:
    data = make_match("EUW1_1", [make_participant(PA, 100, True)], duration=1800)
    assert Match.from_api(data).ended_at is None
    data["info"]["gameStartTimestamp"] = 1_700_000_000_000
    assert Match.from_api(data).ended_at == 1_700_001_800
    data["info"]["gameEndTimestamp"] = 1_700_001_900_500
    assert Match.from_api(data).ended_at == 1_700_001_900


def test_files_comptees() -> None:
    def match(queue: int) -> Match:
        return Match.from_api(make_match("EUW1_1", [make_participant(PA, 100, True)], queue=queue))

    assert [q for q in (420, 440, 400, 430, 480, 490) if counts_for_leaderboard(match(q))] == [
        420, 440, 400, 430, 480, 490,
    ]  # fmt: skip
    assert not any(counts_for_leaderboard(match(q)) for q in (450, 1700, 900, 700))


# ── Embed ───────────────────────────────────────────────────
def test_embed_classement() -> None:
    week = Week.containing(paris(2026, 12, 2))
    embed = build_leaderboard_embed(
        [result("Alice", 4, 3), result("Bob", 1, 0), result("Chloé", 5, 1), result("Dan", 2, 1)],
        week,
        "🏆  Classement de la semaine",
    )
    assert embed.description == "Semaine du 30 novembre au 6 décembre 2026"
    games, wins = embed.fields
    assert games.value.split("\n") == [
        "🥇 **Chloé#EUW** — 5 parties (1V / 4D)",
        "🥈 **Alice#EUW** — 4 parties (3V / 1D)",
        "🥉 **Dan#EUW** — 2 parties (1V / 1D)",
    ]
    assert wins.value.split("\n") == [
        "🥇 **Alice#EUW** — 3 victoires (75% de victoires)",
        "🥈 **Dan#EUW** — 1 victoire (50% de victoires)",
        "🥉 **Chloé#EUW** — 1 victoire (20% de victoires)",
    ]


def test_embed_semaine_vide() -> None:
    embed = build_leaderboard_embed([], Week.containing(paris(2026, 12, 2)), "titre")
    assert "Aucune partie" in embed.description
    assert embed.fields == []


# ── Boucle de suivi ─────────────────────────────────────────
async def test_les_parties_detectees_sont_enregistrees(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()  # premier passage : pas de résultat enregistré
    riot.match_ids[PA] = ["EUW1_400", "EUW1_200", "EUW1_100"]
    riot.match_ids[PB] = ["EUW1_301", "EUW1_300", "EUW1_250", "EUW1_200", "EUW1_100"]

    await tracking.run_cycle()

    now = int(time.time())
    results = {r.puuid: r for r in db.results_between(GUILD_ID, now - 60, now + 60)}
    # Alice : EUW1_200 compte, l'ARAM (EUW1_400) non.
    assert (results[PA].games, results[PA].wins) == (1, 1)
    # Bob : 1 victoire (EUW1_200) + 2 défaites ; le remake (EUW1_250) ne compte pas.
    assert (results[PB].games, results[PB].wins) == (3, 1)


# ── Commande /leaderboard ───────────────────────────────────
async def test_commande_leaderboard(tracked_bot, cmds, db) -> None:
    db.record_match_result(PA, GUILD_ID, "EUW1_1", True, int(time.time()))

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.leaderboard, it, None)
    (embed,) = embeds_of(it.sent[0])
    assert embed.title == "🏆  Classement de la semaine"
    assert "**Alice#EUW** — 1 partie" in embed.fields[0].value

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.leaderboard, it, app_commands.Choice(name="Semaine dernière", value=1))
    (embed,) = embeds_of(it.sent[0])
    assert embed.title == "📅  Classement de la semaine dernière"
    assert embed.fields == []


# ── Récap du lundi ──────────────────────────────────────────
async def test_recap_du_lundi(tracked_bot, tracking, db, channel, channel_2) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.set_channel(GUILD_2, CHANNEL_2)
    db.record_match_result(PA, GUILD_ID, "EUW1_1", True, ts(2026, 12, 3, 21, 0))
    db.record_match_result(PB, GUILD_ID, "EUW1_2", False, ts(2026, 12, 8, 9, 0))  # semaine en cours

    await tracking.post_weekly_recap(now=paris(2026, 12, 7, 10, 0))

    (message,) = channel.sent
    (embed,) = embeds_of(message)
    assert embed.title == "📅  Classement de la semaine dernière"
    assert embed.description == "Semaine du 30 novembre au 6 décembre 2026"
    assert "Bob" not in embed.fields[0].value
    # Personne n'a joué sur le serveur 2 : pas de message.
    assert channel_2.sent == []


# ── Awards de la semaine ────────────────────────────────────
def game(
    name: str,
    match_id: str,
    win: bool,
    k: int = 5,
    d: int = 5,
    a: int = 5,
    vision: int = 20,
    champ: str = "Ahri",
    team: int = 100,
    lp: int | None = None,
) -> PlayedGame:
    return PlayedGame(name, "EUW", f"puuid-{name}", match_id, win, k, d, a, vision, champ, team, lp)


def test_awards_toutes_categories() -> None:
    games = [
        # Alice & Bob en duo : 2 victoires, 1 défaite.
        game("Alice", "M1", True, k=10, d=1, a=10, champ="Yasuo", lp=20),
        game("Bob", "M1", True, d=8, vision=5, champ="Garen"),
        game("Alice", "M2", True, k=8, d=2, a=6, champ="Yasuo", lp=22),
        game("Bob", "M2", True, d=9, vision=4, champ="Darius"),
        game("Alice", "M3", False, k=2, d=4, a=3, champ="Yasuo", lp=-18),
        game("Bob", "M3", False, d=10, vision=6, champ="Teemo"),
        # Bob & Chloé : 0V / 2D ensemble. Chloé perd des LP.
        game("Bob", "M4", False, d=3, vision=3, champ="Lux", team=200),
        game("Chloé", "M4", False, vision=40, team=200, lp=-20),
        game("Bob", "M5", False, d=2, vision=2, champ="Zed"),
        game("Chloé", "M5", False, vision=40, lp=-19),
        # Dan joue contre Alice : pas un duo.
        game("Dan", "M3", True, team=200),
    ]

    assert compute_awards(games) == [
        "📈 **Plus gros grimpeur** : **Alice#EUW** (+24 LP)",
        "📉 **Plus grosse chute** : **Chloé#EUW** (−39 LP)",
        "🤝 **Meilleur duo** : **Alice#EUW** & **Bob#EUW** (2V / 1D ensemble)",
        "💔 **Duo maudit** : **Bob#EUW** & **Chloé#EUW** (0V / 2D ensemble)",
        "🎯 **Meilleur KDA** : **Alice#EUW** (5.57 KDA sur 3 parties)",
        "💀 **Le plus de morts** : **Bob#EUW** (32 morts en 5 parties)",
        "🙈 **Pire vision** : **Bob#EUW** (4.0 de vision par partie)",
        "🔁 **Champion le plus spammé** : **Alice#EUW** (3 parties sur Yasuo)",
    ]


def test_awards_sans_assez_de_parties() -> None:
    games = [game("Alice", "M1", True), game("Alice", "M2", False, champ="Lux")]
    # 2 parties : ni KDA, ni vision, ni champion spammé, ni LP ; seules les morts comptent.
    assert compute_awards(games) == ["💀 **Le plus de morts** : **Alice#EUW** (10 morts en 2 parties)"]


def test_awards_ignorent_les_parties_sans_stats() -> None:
    old = PlayedGame("Alice", "EUW", "puuid-Alice", "M1", True, None, None, None, None, None, None, None)
    assert compute_awards([old]) == []


def test_embed_awards() -> None:
    assert build_awards_embed([]) is None
    embed = build_awards_embed(["🎯 **Meilleur KDA** : **Alice#EUW** (5.29 KDA sur 3 parties)"])
    assert embed.title == "🏅  Les Awards de la semaine"


async def test_stats_et_lp_enregistres_par_la_boucle(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.match_ids[PB] = ["EUW1_200", "EUW1_100"]
    riot.lps[PA] = 71

    await tracking.run_cycle()

    now = int(time.time())
    games = {g.puuid: g for g in db.games_between(GUILD_ID, now - 60, now + 60)}
    alice = games[PA]
    assert (alice.kills, alice.deaths, alice.assists, alice.vision) == (5, 2, 7, 20)
    assert (alice.champion, alice.team_id, alice.lp_delta) == ("Ahri", 100, 21)
    assert games[PB].champion == "Lux" and games[PB].lp_delta == 0


async def test_recap_avec_awards(tracked_bot, tracking, db, channel) -> None:
    when = ts(2026, 12, 3, 21, 0)
    for i in range(3):
        stats = GameStats(kills=4, deaths=2, assists=6, vision=15, champion="Ahri", team_id=100)
        db.record_match_result(PA, GUILD_ID, f"EUW1_{i}", True, when + i, stats=stats, lp_delta=20)

    await tracking.post_weekly_recap(now=paris(2026, 12, 7, 10, 0))

    leaderboard, awards = embeds_of(channel.sent[0])
    assert leaderboard.title == "📅  Classement de la semaine dernière"
    assert awards.description.split("\n")[0] == "📈 **Plus gros grimpeur** : **Alice#EUW** (+60 LP)"
    assert "🔁 **Champion le plus spammé** : **Alice#EUW** (3 parties sur Ahri)" in awards.description


def test_awards_en_anglais() -> None:
    games = [game("Alice", "M1", False, d=6), game("Alice", "M2", False, d=4)]
    assert compute_awards(games, "en") == ["💀 **Most deaths**: **Alice#EUW** (10 deaths in 2 games)"]
    embed = build_awards_embed(compute_awards(games, "en"), "en")
    assert embed.title == "🏅  Awards of the week"
    assert embed.footer.text == "Averages from 3 games, duos from 2 games together"
