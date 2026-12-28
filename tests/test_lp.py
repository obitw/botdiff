"""LP dans /profile : historique des LP (enregistrement, reconstitution à la migration) et courbe."""

from __future__ import annotations

import sqlite3
import time

import pytest
from PIL import Image

from cogs.tracking import _save_rank
from database import MIGRATIONS, Database
from embeds.lp import lp_stats
from embeds.lp_chart import _split_by_tier, draw_lp_chart, grid_levels
from embeds.views import ProfileButton
from lp_history import (
    DAY,
    LpChange,
    LpHistory,
    LpPoint,
    changes,
    missing_games,
    peak,
    with_current,
    with_estimate,
)
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO
from ranks import Rank, rank_from_total
from riot_api import RiotAPIError

from .conftest import (
    GUILD_2,
    GUILD_ID,
    PA,
    PB,
    FakeInteraction,
    embeds_of,
    files_of,
    invoke,
    make_match,
    make_participant,
)

NOW = 1_800_000_000


# ── Calculs ─────────────────────────────────────────────────
@pytest.mark.parametrize(
    "rank",
    [Rank("IRON", "IV", 0), Rank("GOLD", "II", 54), Rank("DIAMOND", "I", 99), Rank("MASTER", "I", 320)],
)
def test_rang_depuis_le_total(rank) -> None:
    assert rank_from_total(rank.total_lp) == rank


def test_variations_et_pic() -> None:
    points = [LpPoint(NOW - 40 * DAY, 1000), LpPoint(NOW - 10 * DAY, 1300), LpPoint(NOW - DAY, 1250)]
    assert changes(points, NOW) == [LpChange(30, 250), LpChange(7, -50)]
    assert peak(points) == points[1]


def test_variation_depuis_le_debut_si_historique_court() -> None:
    points = [LpPoint(NOW - 3 * DAY, 1000), LpPoint(NOW - DAY, 1040)]
    assert changes(points, NOW) == [LpChange(None, 40)]


def test_rang_actuel_ajoute_s_il_a_bouge() -> None:
    points = [LpPoint(1, 100)]
    assert with_current(points, 100, 5) == points
    assert with_current(points, None, 5) == points
    assert with_current(points, 80, 5) == [LpPoint(1, 100), LpPoint(5, 80)]


# ── Courbe ──────────────────────────────────────────────────
def test_lignes_de_repere() -> None:
    assert grid_levels(700, 1650) == [400, 800, 1200, 1600, 2000]
    # Au moins trois tiers, en s'éloignant du bord le plus proche.
    assert grid_levels(2290, 2420) == [1600, 2000, 2400, 2800]
    assert grid_levels(1230, 1300) == [800, 1200, 1600, 2000]
    assert grid_levels(0, 50) == [0, 400, 800, 1200]  # rien sous Iron IV


def test_segment_coupe_a_chaque_tier() -> None:
    up = _split_by_tier(LpPoint(0, 1150), LpPoint(100, 1250))
    assert [(p[1], p[3]) for p in up] == [(1150, 1200), (1200, 1250)]
    assert up[0][2] == 50
    down = _split_by_tier(LpPoint(0, 1250), LpPoint(100, 1150))
    assert [(p[1], p[3]) for p in down] == [(1250, 1200), (1200, 1150)]
    assert _split_by_tier(LpPoint(0, 1250), LpPoint(100, 1250))[0][2] == 100


@pytest.mark.parametrize("totals", [(0, 20), (1250, 1250), (1190, 1210), (2700, 3900), (0, 3000)])
def test_image_de_la_courbe(totals) -> None:
    chart = draw_lp_chart([LpPoint(i, total) for i, total in enumerate(totals)], "1", "2")
    assert chart.size == (2000, 528)


def test_classees_espacees_regulierement() -> None:
    """Une pause de plusieurs jours ne change pas le dessin."""
    totals = (1200, 1220, 1205, 1230)
    regular = [LpPoint(i * 1800, total) for i, total in enumerate(totals)]
    paused = [LpPoint(p.at + (5 * DAY if i > 1 else 0), p.total) for i, p in enumerate(regular)]
    assert draw_lp_chart(regular, "1", "2").tobytes() == draw_lp_chart(paused, "1", "2").tobytes()


# ── Base ────────────────────────────────────────────────────
def test_points_identiques_ignores(db) -> None:
    db.record_lp(PA, QUEUE_RANKED_SOLO, 1200, 10)
    db.record_lp(PA, QUEUE_RANKED_SOLO, 1200, 20)
    db.record_lp(PA, QUEUE_RANKED_SOLO, 1220, 30)
    db.record_lp(PA, QUEUE_RANKED_FLEX, 900, 30)
    assert db.lp_history(PA, QUEUE_RANKED_SOLO) == [LpPoint(10, 1200), LpPoint(30, 1220)]


def test_efface_quand_plus_aucun_serveur_ne_suit(db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.add_player("Alice", "EUW", PA, GUILD_2)
    db.record_lp(PA, QUEUE_RANKED_SOLO, 1200, 10)
    db.remove_player("Alice", "EUW", GUILD_ID)
    assert db.lp_history(PA, QUEUE_RANKED_SOLO)
    db.remove_player("Alice", "EUW", GUILD_2)
    assert not db.lp_history(PA, QUEUE_RANKED_SOLO)


def test_migration_reconstitue_le_passe(tmp_path) -> None:
    path = tmp_path / "v11.db"
    conn = sqlite3.connect(path)
    for migration in MIGRATIONS[:11]:
        migration(conn)
    conn.execute("PRAGMA user_version = 11")
    conn.execute(
        "INSERT INTO tracked_players (riot_id, tag, puuid, guild_id, solo_tier, solo_rank, solo_lp,"
        " flex_tier, flex_rank, flex_lp) VALUES ('A', 'EUW', ?, 1, 'GOLD', 'IV', 10, 'SILVER', 'I', 5)",
        (PA,),
    )
    games = [(1000, 20, None), (2000, -15, 420), (3000, None, 400), (4000, 25, 420)]
    for i, (ended_at, delta, queue) in enumerate(games):
        conn.execute(
            "INSERT INTO match_results (puuid, guild_id, match_id, win, ended_at, lp_delta, duration, queue_id)"
            " VALUES (?, 1, ?, 1, ?, ?, 600, ?)",
            (PA, f"M{i}", ended_at, delta, queue),
        )
    conn.commit()
    conn.close()

    database = Database(path)
    assert database.lp_history(PA, QUEUE_RANKED_SOLO) == [
        LpPoint(400, 1180), LpPoint(1000, 1200), LpPoint(2000, 1185), LpPoint(4000, 1210),
    ]  # fmt: skip
    (flex,) = database.lp_history(PA, QUEUE_RANKED_FLEX)
    assert flex.total == 1105
    database.close()


async def test_suivi_enregistre_les_lp(tracked_bot, tracking, riot, db) -> None:
    await tracking.run_cycle()  # premier passage : point de départ
    with db.conn:
        db.conn.execute("UPDATE lp_history SET recorded_at = recorded_at - 60")
    riot.match_ids[PA] = ["EUW1_200", "EUW1_100"]
    riot.lps[PA] = 72
    await tracking.run_cycle()
    totals = [p.total for p in db.lp_history(PA, QUEUE_RANKED_SOLO)]
    assert totals[-1] - totals[0] == 22


# ── /profile ────────────────────────────────────────────────
def _history(db, queue: int = QUEUE_RANKED_SOLO) -> None:
    now = int(time.time())
    for days, total in ((40, 1200), (10, 1580), (1, 1540)):
        db.record_lp(PA, queue, total, now - days * DAY)


async def test_courbe_dans_le_profil(tracked_bot, cmds, db) -> None:
    _history(db)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.profile, it, "Alice")
    (embed,) = embeds_of(it.sent[0])
    fields = {f.name: f.value for f in embed.fields}
    assert fields["Évolution des LP"].startswith(
        "30 jours : **+350 LP** · 7 jours : **−30 LP** · pic Or I 80 LP ("
    )
    (file,) = it.sent[0]["files"]
    assert Image.open(file.fp).size == (2000, 1500)  # proportions que Discord affiche sans réduire la largeur


async def test_pas_de_courbe_flex(tracked_bot, cmds, db) -> None:
    _history(db, QUEUE_RANKED_FLEX)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.profile, it, "Alice")
    assert "Évolution des LP" not in {f.name for f in embeds_of(it.sent[0])[0].fields}


def test_lp_flex_pas_enregistres(db) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    (player,) = db.list_players(GUILD_ID)
    _save_rank(db, player, QUEUE_RANKED_FLEX, Rank("GOLD", "I", 10))
    _save_rank(db, player, QUEUE_RANKED_SOLO, Rank("GOLD", "I", 10))
    assert not db.lp_history(PA, QUEUE_RANKED_FLEX)
    assert db.lp_history(PA, QUEUE_RANKED_SOLO)


async def test_courbe_avec_le_bouton_profil(tracked_bot, db) -> None:
    _history(db)
    it = FakeInteraction(tracked_bot)
    await ProfileButton(PA).callback(it)
    assert "Évolution des LP" in {f.name for f in embeds_of(it.sent[0])[0].fields}


async def test_profil_sans_courbe(bot, cmds, db) -> None:
    """Pas d'historique, ou joueur suivi seulement sur un autre serveur : profil habituel."""
    db.add_player("Alice", "EUW", PA, GUILD_2)
    _history(db)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, it, "Alice", "EUW")
    db.add_player("Bob", "EUW", PB, GUILD_ID)
    other = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, other, "Bob")
    for sent in (it.sent[0], other.sent[0]):
        (embed,) = embeds_of(sent)
        assert "Évolution des LP" not in {f.name for f in embed.fields}
        assert embed.footer.text.startswith("Champions favoris : ")
        assert files_of(sent) == ["profile.png"]


# ── Courbe estimée avant le suivi ───────────────────────────
def test_estimation_remonte_les_parties() -> None:
    now = LpPoint(10_000, 1250)
    games = [(9_000, True), (8_000, False), (7_000, True)]  # de la plus récente à la plus ancienne
    assert with_estimate([now], games) == [
        LpPoint(5_200, 1230, True), LpPoint(7_000, 1250, True), LpPoint(8_000, 1230, True), now,
    ]  # fmt: skip
    # Joueur suivi : seules les parties d'avant le premier point comptent.
    real = [LpPoint(8_500, 1200), LpPoint(9_000, 1222)]
    assert with_estimate(real, games)[-2:] == real
    assert [p.total for p in with_estimate(real, games)] == [1200, 1220, 1200, 1222]
    assert min(p.total for p in with_estimate([LpPoint(10_000, 10)], games[:1] * 3)) == 0  # pas sous Iron IV


def test_nombre_de_parties_a_estimer() -> None:
    now = [LpPoint(1, 100)]
    assert missing_games(now, 200) == 30
    assert missing_games(now, 12) == 7  # nouvelle saison : pas avant les placements
    assert missing_games(now, 3) == 0
    assert missing_games([], 200) == 0  # non classé
    assert missing_games(now * 31, 200) == 0  # suivi depuis assez longtemps


def test_chiffres_sans_les_points_estimes() -> None:
    points = [LpPoint(NOW - 40 * DAY, 1000, True), LpPoint(NOW - 10 * DAY, 1300), LpPoint(NOW, 1250)]
    assert [stat.value for stat in lp_stats(LpHistory(points, NOW))] == ["−50 LP", "−50 LP", "Or III 0 LP"]
    assert lp_stats(LpHistory(points[:1] + points[-1:], NOW)) == []


def test_pointilles_seulement_sur_la_partie_estimee() -> None:
    def ink(estimated: bool) -> int:
        points = [LpPoint(i, 1000 + 20 * i, estimated) for i in range(10)]
        return sum(draw_lp_chart(points, "1", "2").getchannel("A").histogram()[200:])

    assert ink(True) < ink(False)


def _solo_games(monkeypatch, riot, wins: list[bool]) -> None:
    """Classées Solo/Duo terminées de PA, une par jour, de la plus récente à la plus ancienne."""
    import tests.conftest as conftest

    now, ids = int(time.time()), []
    for i, win in enumerate(wins):
        match_id = f"EUW1_9{i:02}"
        data = make_match(match_id, [make_participant(PA, 100, win), make_participant(PB, 200, not win)])
        data["info"]["gameEndTimestamp"] = (now - (i + 1) * DAY) * 1000
        monkeypatch.setitem(conftest.MATCHES, match_id, data)
        ids.append(match_id)
    riot.match_ids[PA] = ids


async def test_courbe_estimee_d_un_joueur_non_suivi(bot, cmds, riot, monkeypatch) -> None:
    _solo_games(monkeypatch, riot, [True, True, False])
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, it, "Alice", "EUW")
    (file,) = it.sent[0]["files"]
    assert Image.open(file.fp).size == (2000, 1500)  # avec la courbe
    # Mais aucun chiffre : ils ne seraient pas fiables.
    assert "Évolution des LP" not in {f.name for f in embeds_of(it.sent[0])[0].fields}


async def test_estimation_impossible_profil_quand_meme(bot, cmds, riot, monkeypatch) -> None:
    async def fail(*_, queue=None, **__):
        if queue is not None:
            raise RiotAPIError(503, "down")
        return []

    monkeypatch.setattr(riot, "get_match_ids", fail)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.profile, it, "Alice", "EUW")
    (file,) = it.sent[0]["files"]
    assert Image.open(file.fp).height < 1500  # carte sans courbe
