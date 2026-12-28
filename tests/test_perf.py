"""Commandes rapides : données Riot récentes réutilisées, pas d'appel inutile pour un joueur suivi."""

from __future__ import annotations

import time

from .conftest import PA, FakeInteraction, invoke


async def test_ids_en_cache_et_fusion(riot) -> None:
    riot.match_ids[PA] = [f"EUW1_{i}" for i in range(20, 0, -1)]
    assert await riot.recent_match_ids(PA, 10) == [f"EUW1_{i}" for i in range(20, 10, -1)]
    assert riot.calls["match_ids"] == 1
    # une commande accepte des données récentes : pas de nouvel appel
    assert len(await riot.recent_match_ids(PA, 5, max_age=60)) == 5
    assert riot.calls["match_ids"] == 1
    # la boucle de suivi (5 derniers, toujours frais) voit une nouvelle partie...
    riot.match_ids[PA] = ["EUW1_21", *riot.match_ids[PA]]
    assert await riot.recent_match_ids(PA, 5) == ["EUW1_21", "EUW1_20", "EUW1_19", "EUW1_18", "EUW1_17"]
    # ...et le cache garde les plus anciens déjà connus : 10 derniers servis sans appel
    assert await riot.recent_match_ids(PA, 10, max_age=60) == [f"EUW1_{i}" for i in range(21, 11, -1)]
    assert riot.calls["match_ids"] == 2


async def test_cache_perime_ou_trop_court(riot, monkeypatch) -> None:
    riot.match_ids[PA] = [f"EUW1_{i}" for i in range(10, 0, -1)]
    await riot.recent_match_ids(PA, 3)
    await riot.recent_match_ids(PA, 5, max_age=60)  # pas assez de matchs en cache
    assert riot.calls["match_ids"] == 2
    real = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real() + 120)
    await riot.recent_match_ids(PA, 5, max_age=60)  # trop vieux
    assert riot.calls["match_ids"] == 3


async def test_rang_en_cache(riot) -> None:
    await riot.league_entries(PA)
    await riot.league_entries(PA, max_age=60)
    assert riot.calls["league"] == 1
    await riot.league_entries(PA)  # max_age = 0 : toujours frais (boucle de suivi)
    assert riot.calls["league"] == 2


async def test_profil_d_un_joueur_suivi_sans_appel_account(tracked_bot, cmds, riot, monkeypatch) -> None:
    puuid_calls = []

    async def no_lookup(name, tag):
        puuid_calls.append((name, tag))
        raise AssertionError("le PUUID d'un joueur suivi vient de la base")

    monkeypatch.setattr(riot, "get_player", no_lookup)
    await invoke(cmds, cmds.profile, FakeInteraction(tracked_bot), "Alice", None)
    await invoke(cmds, cmds.history, FakeInteraction(tracked_bot), "Alice", None)
    assert puuid_calls == []


async def test_commandes_reutilisent_la_boucle_de_suivi(tracked_bot, cmds, riot) -> None:
    await riot.recent_match_ids(PA, 10)  # comme la boucle de suivi
    await riot.league_entries(PA)
    before = dict(riot.calls)
    await invoke(cmds, cmds.profile, FakeInteraction(tracked_bot), "Alice", None)
    await invoke(cmds, cmds.history, FakeInteraction(tracked_bot), "Alice", None)
    await invoke(cmds, cmds.profile, FakeInteraction(tracked_bot), "Alice", None)
    # Une seule liste de plus, celle des classées pour la courbe des LP, réutilisée au second profil.
    assert riot.calls["match_ids"] == before["match_ids"] + 1 and riot.calls["league"] == before["league"]


async def test_joueur_avec_peu_de_parties(riot) -> None:
    riot.match_ids[PA] = ["EUW1_2", "EUW1_1"]
    assert await riot.recent_match_ids(PA, 10) == ["EUW1_2", "EUW1_1"]
    assert await riot.recent_match_ids(PA, 5, max_age=60) == ["EUW1_2", "EUW1_1"]
    assert await riot.recent_match_ids(PA, 20, max_age=60) == ["EUW1_2", "EUW1_1"]
    assert riot.calls["match_ids"] == 1  # liste complète : aucune relance
