"""/champion : stats d'un joueur sur un champion, comparées aux moyennes lolalytics de son rang."""

from __future__ import annotations

from typing import Any

import pytest
from discord.app_commands import Choice

import lolalytics
from embeds.champion import compare
from embeds.utils import Champion, find_champion
from lolalytics import ChampionAverages, LolalyticsError, champion_slug, parse_averages, tier_param

from .conftest import MATCHES, PA, FakeInteraction, embeds_of, invoke, make_match, make_participant

REFERENCE = ChampionAverages(
    kills=5.0, deaths=4.0, assists=7.0, cs=160.0, damage=20000.0, gold=11000.0, games=189027
)


class FakeLolalytics:
    def __init__(self, result: ChampionAverages | Exception = REFERENCE) -> None:
        self.result = result
        self.calls: list[tuple[str, str | None, str | None]] = []

    async def averages(self, champion_key: str, tier: str | None, lane: str | None) -> ChampionAverages:
        self.calls.append((champion_key, tier, lane))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _game(
    match_id: str,
    champ: str,
    kills: int,
    deaths: int,
    assists: int,
    position: str = "MIDDLE",
    queue: int = 420,
) -> dict:
    part = make_participant(PA, 100, True, champ, kills=kills, deaths=deaths, assists=assists, damage=22000)
    part.update(goldEarned=12000, teamPosition=position)
    return make_match(match_id, [part], queue=queue)


@pytest.fixture
def ahri_games(monkeypatch: pytest.MonkeyPatch, riot: Any) -> None:
    games = {
        "EUW1_901": _game("EUW1_901", "Ahri", 6, 2, 8),
        "EUW1_902": _game("EUW1_902", "Zed", 10, 1, 2),
        "EUW1_903": _game("EUW1_903", "Ahri", 4, 6, 6),
        "EUW1_904": _game("EUW1_904", "Ahri", 3, 3, 4, position="TOP"),
    }
    for match_id, data in games.items():
        monkeypatch.setitem(MATCHES, match_id, data)
    riot.match_ids[PA] = list(games)


@pytest.fixture
def fake_lola(bot: Any) -> FakeLolalytics:
    bot.lolalytics = FakeLolalytics()
    return bot.lolalytics


async def test_comparaison(bot, cmds, ahri_games, fake_lola) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "ahri", "Alice", "EUW")

    # Rang Solo/Duo du joueur (Gold) et poste le plus joué sur le champion (mid).
    assert fake_lola.calls == [("Ahri", "GOLD", "MIDDLE")]
    embed = embeds_of(it.sent[0])[0]
    assert embed.title == "📊  Ahri — Alice#EUW"
    # 3 parties d'Ahri : 13/11/18 → 4.33 / 3.67 / 6.00 de moyenne, KDA (4.33 + 6) / 3.67 = 2.82.
    assert embed.description == (
        "Comparé aux joueurs **Gold** en **mid** (189,027 parties sur lolalytics)\n"
        "**3 parties** sur Ahri parmi les 4 dernières classées Solo/Duo\n"
        "\n"
        "🔴 **KDA** : 2.82 · moyenne 3.00 (-6 %)\n"
        "🔴 **Kills** : 4.3 · moyenne 5.0 (-13 %)\n"
        "🟢 **Morts** : 3.7 · moyenne 4.0 (-8 %)\n"
        "🔴 **Assists** : 6.0 · moyenne 7.0 (-14 %)\n"
        "⚪ **CS** : 160 · moyenne 160 (+0 %)\n"
        "🟢 **Dégâts** : 22,000 · moyenne 20,000 (+10 %)\n"
        "🟢 **Or** : 12,000 · moyenne 11,000 (+9 %)\n"
        "\n"
        "Au-dessus de la moyenne sur **3** stats sur 7."
    )
    assert embed.footer.text == "Moyennes par partie : lolalytics.com · patch actuel · Solo/Duo"


async def test_classees_par_defaut(bot, cmds, riot, ahri_games, fake_lola) -> None:
    await invoke(cmds, cmds.champion, FakeInteraction(bot), "Ahri", "Alice", "EUW")
    assert riot.match_id_queues == [420]


@pytest.fixture
def ahri_normals(monkeypatch: pytest.MonkeyPatch, riot: Any) -> None:
    games = {
        "EUW1_911": _game("EUW1_911", "Ahri", 6, 2, 8, queue=400),  # Draft
        "EUW1_912": _game("EUW1_912", "Ahri", 20, 10, 30, queue=450),  # ARAM : ignorée
        "EUW1_913": _game("EUW1_913", "Ahri", 4, 6, 6, queue=490),  # Quickplay
    }
    for match_id, data in games.items():
        monkeypatch.setitem(MATCHES, match_id, data)
    riot.match_ids[PA] = list(games)


async def test_parties_normales(bot, cmds, riot, ahri_normals, fake_lola) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Ahri", "Alice", "EUW", Choice(name="Normal", value="normal"))

    assert riot.match_id_queues == [400, 430, 480, 490]
    description = embeds_of(it.sent[0])[0].description
    # L'ARAM n'est pas comptée dans les parties parcourues.
    assert "**2 parties** sur Ahri parmi les 2 dernières normales" in description
    # Seules la Draft et la Quickplay comptent : 10/8/14 → 5.0 kills de moyenne (l'ARAM aurait tout faussé).
    assert "**Kills** : 5.0 · moyenne 5.0" in description


async def test_normales_sans_telecharger_les_aram(bot, cmds, riot, monkeypatch, fake_lola) -> None:
    """Joueur qui fait surtout de l'ARAM : une liste par file normale, puis les 20 plus récentes seulement."""
    ids = []
    for i in range(70):
        match_id = f"EUW1_{1000 - i}"
        queue = (400, 490)[i % 4 // 2] if i % 2 else 450  # une ARAM sur deux, Draft et Quickplay mêlées
        monkeypatch.setitem(MATCHES, match_id, _game(match_id, "Ahri", 5, 5, 5, queue=queue))
        ids.append(match_id)
    riot.match_ids[PA] = ids
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Ahri", "Alice", "EUW", Choice(name="Normal", value="normal"))

    assert riot.match_id_queues == [400, 430, 480, 490]
    assert riot.calls["match_detail"] == 20  # aucune ARAM téléchargée
    assert "**20 parties** sur Ahri parmi les 20 dernières normales" in embeds_of(it.sent[0])[0].description


async def test_que_des_aram(bot, cmds, riot, monkeypatch, fake_lola) -> None:
    ids = [f"EUW1_{1000 - i}" for i in range(30)]
    for match_id in ids:
        monkeypatch.setitem(MATCHES, match_id, _game(match_id, "Ahri", 5, 5, 5, queue=450))
    riot.match_ids[PA] = ids
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Ahri", "Alice", "EUW", Choice(name="Normal", value="normal"))

    assert riot.calls["match_detail"] == 0
    assert it.sent[0]["content"].startswith("❌ Aucune partie de **Ahri**")


async def test_file_sans_pseudo(bot, cmds, riot, ahri_normals, fake_lola) -> None:
    """« $champion Ahri normal » : le 2e mot est la file, pas un pseudo."""
    bot.db.add_player("Alice", "EUW", PA, 1)
    bot.db.link_discord(PA, 1, 42)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Ahri", "normal")
    assert riot.match_id_queues == [400, 430, 480, 490]
    assert embeds_of(it.sent[0])[0].title == "📊  Ahri — Alice#EUW"


async def test_aucune_partie_normale(bot, cmds, ahri_normals, fake_lola) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Wukong", "Alice", "EUW", Choice(name="Normal", value="normal"))
    assert it.sent[0]["content"] == (
        "❌ Aucune partie de **Wukong** dans les 20 dernières normales de **Alice#EUW**."
    )


async def test_lee_sin_en_deux_mots(bot, cmds, ahri_games, fake_lola, monkeypatch) -> None:
    """« $champion Lee Sin » : le 2e mot n'est pas un pseudo."""
    import embeds.utils

    async def champions() -> dict[int, Champion]:
        return {64: Champion("LeeSin", "Lee Sin")}

    monkeypatch.setattr(embeds.utils, "get_champions", champions)
    bot.db.add_player("Alice", "EUW", PA, 1)
    bot.db.link_discord(PA, 1, 42)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Lee", "Sin")
    assert it.sent[0]["content"] == (
        "❌ Aucune partie de **Lee Sin** dans les 20 dernières classées Solo/Duo de **Alice#EUW**."
    )


async def test_champion_inconnu(bot, cmds, fake_lola) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Pikachu", "Alice", "EUW")
    assert it.sent[0]["content"] == "❌ Champion inconnu : **Pikachu**."
    assert fake_lola.calls == []


async def test_aucune_partie_sur_le_champion(bot, cmds, ahri_games, fake_lola) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Wukong", "Alice", "EUW")
    assert it.sent[0]["content"] == (
        "❌ Aucune partie de **Wukong** dans les 20 dernières classées Solo/Duo de **Alice#EUW**."
    )


async def test_lolalytics_indisponible(bot, cmds, ahri_games, fake_lola) -> None:
    fake_lola.result = LolalyticsError("HTTP 503")
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Ahri", "Alice", "EUW")
    assert "lolalytics" in it.sent[0]["content"]


async def test_non_classe_compare_a_tous_les_rangs(bot, cmds, riot, ahri_games, fake_lola) -> None:
    async def unranked(platform: str, puuid: str) -> list:
        return []

    riot.get_league_entries_by_puuid = unranked
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.champion, it, "Ahri", "Alice", "EUW")
    assert fake_lola.calls == [("Ahri", None, "MIDDLE")]
    assert embeds_of(it.sent[0])[0].description.startswith("Comparé aux joueurs **tous rangs** en **mid**")


def test_morts_plus_bas_c_est_mieux() -> None:
    assert compare(3.0, 4.0, higher_is_better=False) == ("🟢", -25)
    assert compare(5.0, 4.0, higher_is_better=False) == ("🔴", 25)
    assert compare(4.1, 4.0, higher_is_better=True) == ("⚪", 2)


def test_recherche_de_champion() -> None:
    champions = {
        62: Champion("MonkeyKing", "Wukong"),
        64: Champion("LeeSin", "Lee Sin"),
        96: Champion("KogMaw", "Kog'Maw"),
        76: Champion("Nidalee", "Nidalee"),
        85: Champion("Kennen", "Kennen"),
    }
    assert find_champion("wukong", champions).key == "MonkeyKing"
    assert find_champion("MonkeyKing", champions).key == "MonkeyKing"
    assert find_champion("lee sin", champions).key == "LeeSin"
    assert find_champion("kogmaw", champions).key == "KogMaw"
    assert find_champion("lee", champions).key == "LeeSin"  # seul nom qui commence ainsi
    assert find_champion("k", champions) is None  # Kennen et Kog'Maw : ambigu
    assert find_champion("", champions) is None


def test_parametres_lolalytics() -> None:
    assert champion_slug("MonkeyKing") == "wukong"
    assert champion_slug("DrMundo") == "drmundo"
    assert tier_param("BRONZE") == "bronze"
    assert tier_param(None) == "all"


def _stat(label: str, value: str) -> str:
    # Même structure que le bloc « Stats » de la page lolalytics.
    return (
        f'<div class="w-[110px] text-[14px]">{label}:</div><div class="relative h-[18px]">'
        f'<div class="absolute text-[14px] font-bold text-[#13052f]">{value}</div>'
        '<div style="width:42%" class="h-[16px]"></div></div>'
    )


PAGE = (
    "<html>"
    '<div><div class="mb-1 font-bold">189,027</div><div class="text-xs text-[#bbbbbb]">Games</div></div>'
    + _stat("Total Damage", "25,601")
    + _stat("Kills", "7.07")
    + _stat("Deaths", "6.46")
    + _stat("Assists", "7.34")
    + _stat("Gold", "11,597")
    + _stat("Minions Killed", "172.43")
    + _stat("Jungle CS", "1.31")
    + "</html>"
)


def test_lecture_de_la_page() -> None:
    averages = parse_averages(PAGE)
    assert averages == ChampionAverages(
        kills=7.07, deaths=6.46, assists=7.34, cs=172.43 + 1.31, damage=25601, gold=11597, games=189027
    )


def test_page_illisible() -> None:
    with pytest.raises(LolalyticsError):
        parse_averages("<html>Nouvelle mise en page</html>")


async def test_client_lolalytics_url_et_cache(monkeypatch) -> None:
    client = lolalytics.Lolalytics()
    calls = []

    async def fetch(url: str, params: dict[str, str]) -> str:
        calls.append((url, params))
        return PAGE

    monkeypatch.setattr(client, "_fetch", fetch)
    await client.averages("MonkeyKing", "GOLD", "UTILITY")
    await client.averages("MonkeyKing", "GOLD", "UTILITY")
    await client.averages("Ahri", None, None)
    assert calls == [
        ("https://lolalytics.com/lol/wukong/build/", {"tier": "gold", "lane": "support"}),
        ("https://lolalytics.com/lol/ahri/build/", {"tier": "all"}),
    ]
