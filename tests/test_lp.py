"""LP dans /profile : historique des LP (enregistrement, reconstitution à la migration) et courbe."""

from __future__ import annotations

import sqlite3
import time

import pytest
from PIL import Image

from cogs.tracking import _save_rank
from database import MIGRATIONS, Database
from embeds.lp_chart import _split_by_tier, draw_lp_chart, grid_levels
from embeds.views import ProfileButton
from lp_history import DAY, LpChange, LpPoint, changes, peak, with_current
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO
from ranks import Rank, rank_from_total

from .conftest import GUILD_2, GUILD_ID, PA, PB, FakeInteraction, embeds_of, files_of, invoke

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
        "30 jours : **+350 LP** · 7 jours : **−30 LP** · pic Gold I 80 LP ("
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
