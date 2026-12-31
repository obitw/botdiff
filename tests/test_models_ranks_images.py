"""Tests des modèles, de la logique de rang et du cache d'images."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest
from PIL import Image

import embeds.images as images
from embeds import cards
from embeds.cards import game_badges
from embeds.match import alert_text, intro_key
from i18n import VariantPicker
from leaderboard import TIMEZONE
from models import Match, PlayerRef, match_sort_key
from ranks import TIER_ORDER, Rank, detect_rank_change, find_solo_queue, rank_value, tier_name

from .conftest import MATCHES, PA, PB, make_match, make_participant, variants_of

ALICE = PlayerRef("Alice", "EUW", PA)


# ── Modèles ─────────────────────────────────────────────────
def test_match_from_api() -> None:
    match = Match.from_api(MATCHES["EUW1_200"])
    assert match.match_id == "EUW1_200"
    assert match.is_ranked_solo
    p = match.participant(PA)
    assert (p.champion, p.cs, p.items, p.spells) == ("Ahri", 160, (3089, 3020, 3340), (4, 14))
    assert p.kda == 6.0
    assert match.participant("absent") is None


def test_phrase_selon_le_resultat() -> None:
    def key(match_id: str, *puuids: str) -> str:
        return intro_key(Match.from_api(MATCHES[match_id]), list(puuids))

    assert key("EUW1_100", PA) == "game_won_ranked"
    assert key("EUW1_100", PB) == "game_lost_ranked"
    assert key("EUW1_200", PA, PB) == "game_won_many_ranked"
    assert key("EUW1_300", PB, "absent") == "game_lost_ranked"
    # Équipes opposées : une gagne, l'autre perd.
    assert key("EUW1_100", PA, PB) == "game_versus_ranked"
    assert key("EUW1_250", PB) == "game_remake"
    # ARAM : phrases générales et phrases de l'ARAM, jamais de LP.
    assert key("EUW1_400", PA) == "game_won_aram"
    assert key("EUW1_402", PA) == "game_lost_aram"


def test_arene_victoire_d_apres_la_place() -> None:
    from models import Participant

    sixth = Participant.from_api({**MATCHES["EUW1_1700"]["info"]["participants"][0], "placement": 6})
    assert (sixth.placement, sixth.win) == (6, False)
    assert Match.from_api(MATCHES["EUW1_1700"]).participants[0].win
    assert Match.from_api(MATCHES["EUW1_1700"]).mode == "arena"
    assert Match.from_api(MATCHES["EUW1_400"]).mode == "aram"
    assert Match.from_api(MATCHES["EUW1_440"]).mode == "ranked"


def test_remake() -> None:
    match = Match.from_api(MATCHES["EUW1_250"])
    assert match.is_remake(match.participants[0])


def test_match_sort_key() -> None:
    assert sorted(["EUW1_300", "EUW1_25", "EUW1_100"], key=match_sort_key) == [
        "EUW1_25",
        "EUW1_100",
        "EUW1_300",
    ]
    assert match_sort_key("invalide") == 0


# ── Rangs ───────────────────────────────────────────────────
def test_rank_value_ordre() -> None:
    assert rank_value("GOLD", "I") < rank_value("PLATINUM", "IV")
    assert rank_value("SILVER", "II") < rank_value("SILVER", "I")
    assert rank_value("MASTER", "I") < rank_value("CHALLENGER", "I")


def test_find_solo_queue() -> None:
    entries = [{"queueType": "RANKED_FLEX_SR"}, {"queueType": "RANKED_SOLO_5x5", "tier": "GOLD"}]
    assert find_solo_queue(entries)["tier"] == "GOLD"
    assert find_solo_queue([]) is None


def test_pas_de_changement() -> None:
    assert detect_rank_change(ALICE, Rank("GOLD", "I"), Rank("GOLD", "I")) is None
    assert detect_rank_change(ALICE, None, Rank("GOLD", "I")) is None


@pytest.mark.parametrize(
    "old, new, key",
    [
        (Rank("GOLD", "I"), Rank("PLATINUM", "IV"), "tier_up"),
        (Rank("GOLD", "II"), Rank("GOLD", "I"), "rank_up"),
        (Rank("GOLD", "IV"), Rank("SILVER", "I"), "tier_down"),
        (Rank("GOLD", "I"), Rank("GOLD", "II"), "rank_down"),
        (Rank("IRON", "III"), Rank("IRON", "IV"), "rank_down"),  # rien en dessous
    ],
)
def test_messages_de_changement(old, new, key) -> None:
    change = detect_rank_change(ALICE, old, new)
    assert change.key == key
    params = {"name": "**Alice#EUW**", "old": old.label("fr"), "new": new.label("fr")}
    expected = variants_of(key, **params)
    # Toutes les formulations sont atteignables, et toutes citent le nouveau rang.
    assert {change.message(index=i) for i in range(len(expected))} == expected
    assert all(f"**{new.label('fr')}**" in text for text in expected)


def test_descente_en_division_iv_cite_le_tier_en_dessous() -> None:
    change = detect_rank_change(ALICE, Rank("EMERALD", "III"), Rank("EMERALD", "IV"))
    assert change.key == "rank_down_last"
    params = {"name": "**Alice#EUW**", "old": "Émeraude III", "new": "Émeraude IV", "below": "le Platine"}
    expected = variants_of("rank_down_last", **params)
    assert {change.message(index=i) for i in range(len(expected))} == expected
    assert all("**Émeraude IV**" in text and "le Platine" in text for text in expected)


def test_noms_des_rangs_dans_chaque_langue() -> None:
    assert [tier_name(tier, "fr") for tier in TIER_ORDER] == [
        "Fer", "Bronze", "Argent", "Or", "Platine", "Émeraude", "Diamant", "Maître", "Grand Maître", "Challenger",
    ]  # fmt: skip
    assert [tier_name(tier, "en") for tier in TIER_ORDER] == [tier.title() for tier in TIER_ORDER]
    change = detect_rank_change(ALICE, Rank("GOLD", "III"), Rank("GOLD", "IV"))
    assert change.message("fr").endswith("d'Or III à **Or IV**. Juste en dessous, c'est l'Argent.")
    assert change.message("en").endswith("from Gold III to **Gold IV**. Right below: Silver.")


# ── Cache d'images ──────────────────────────────────────────
class _FakeResponse:
    def __init__(self, data: bytes, status: int = 200) -> None:
        self.status, self._data = status, data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def read(self) -> bytes:
        return self._data


class _FakeSession:
    def __init__(self, status: int = 200) -> None:
        self.urls: list[str] = []
        self.status = status
        buf = __import__("io").BytesIO()
        Image.new("RGBA", (10, 10)).save(buf, format="PNG")
        self.png = buf.getvalue()

    def get(self, url: str):
        self.urls.append(url)
        return _FakeResponse(self.png, self.status)


@pytest.fixture
def real_download(monkeypatch):
    """Rétablit le vrai download_image (désactivé par défaut) avec une session factice."""
    monkeypatch.setattr(images, "download_image", _ORIGINAL_DOWNLOAD)
    monkeypatch.setattr(images, "_image_cache", type(images._image_cache)())
    session = _FakeSession()
    monkeypatch.setattr(images.utils, "get_session", lambda: session)
    return session


_ORIGINAL_DOWNLOAD = images.download_image


async def test_images_mises_en_cache(real_download) -> None:
    await images.download_image("http://x/a.png")
    await images.download_image("http://x/a.png")
    await images.download_image("http://x/b.png")
    assert real_download.urls == ["http://x/a.png", "http://x/b.png"]


async def test_echec_non_mis_en_cache(real_download) -> None:
    real_download.status = 404
    assert await images.download_image("http://x/a.png") is None
    real_download.status = 200
    assert await images.download_image("http://x/a.png") is not None
    assert len(real_download.urls) == 2


async def test_cache_borne(real_download, monkeypatch) -> None:
    monkeypatch.setattr(images, "IMAGE_CACHE_SIZE", 2)
    for name in "abc":
        await images.download_image(f"http://x/{name}.png")
    assert list(images._image_cache) == ["http://x/b.png", "http://x/c.png"]


def test_lp_line() -> None:
    from ranks import lp_line

    assert lp_line(Rank("GOLD", "II", 90), Rank("GOLD", "I", 12), "fr") == "**+22 LP** · Or I, 12 LP"
    assert lp_line(Rank("GOLD", "IV", 10), Rank("SILVER", "I", 85), "fr") == "**−25 LP** · Argent I, 85 LP"
    assert lp_line(Rank("DIAMOND", "I", 90), Rank("MASTER", "I", 15), "fr") == "**+25 LP** · Maître I, 15 LP"
    assert lp_line(Rank("MASTER", "I", 400), Rank("GRANDMASTER", "I", 420), "fr") == (
        "**+20 LP** · Grand Maître I, 420 LP"
    )
    # Ancien LP inconnu (joueur suivi avant la mise à jour) : rang seul.
    assert lp_line(Rank("GOLD", "I"), Rank("GOLD", "I", 12), "fr") == "Or I, 12 LP"
    assert lp_line(None, Rank("GOLD", "I", 12), "fr") == "Or I, 12 LP"


# ── Images de la carte ──────────────────────────────────────
@pytest.mark.parametrize(("position", "known"), [("MIDDLE", True), ("", False), ("Invalid", False)])
async def test_icones_de_la_carte(position, known) -> None:
    raw = make_match("EUW1_1", [{**make_participant(PA, 100, True), "teamPosition": position}])
    _spells, _items, icon = await images.game_icons(Match.from_api(raw).participants[0])
    assert (icon is not None) == known  # ARAM, Arène : pas de poste


async def test_grandes_images_pas_gardees_en_memoire(real_download, monkeypatch) -> None:
    monkeypatch.setattr(images, "MAX_REMEMBERED_WIDTH", 0)
    assert await images.download_image("http://x/a.png") is not None
    assert not images._image_cache


# ── Phrase selon la performance ─────────────────────────────
def _perf_match(win: bool, *players: tuple, queue: int = 420) -> Match:
    """Équipe de cinq : les joueurs donnés (kills, morts, assists, dégâts, poste), puis des mates moyens."""
    mates = [(5, 5, 6, 20000, "")] * (5 - len(players))
    parts = [
        {**make_participant(f"p{i}", 100, win, "Ahri", k, d, a, dmg), "teamPosition": position}
        for i, (k, d, a, dmg, position) in enumerate((*players, *mates))
    ]
    return Match.from_api(make_match("EUW1_1", parts, queue=queue))


CARRY = (18, 3, 6, 45000, "MIDDLE")
FEEDER = (1, 11, 4, 9000, "TOP")
AVERAGE = (5, 5, 6, 20000, "BOTTOM")


@pytest.mark.parametrize(
    "win, player, key",
    [
        (True, CARRY, "game_won_carry"),
        (True, FEEDER, "game_won_carried"),
        (True, AVERAGE, "game_won_ranked"),
        (False, CARRY, "game_lost_unlucky"),
        (False, FEEDER, "game_lost_feed"),
        (False, AVERAGE, "game_lost_ranked"),
        (True, (1, 3, 18, 9000, "UTILITY"), "game_won_carry"),  # support : peu de dégâts, partout
        (True, (2, 1, 3, 12000, "TOP"), "game_won_ranked"),  # bon KDA, mais rien porté
        (False, (9, 12, 4, 38000, "MIDDLE"), "game_lost_ranked"),  # beaucoup de morts, mais des dégâts
    ],
)
def test_phrase_selon_la_performance(win, player, key) -> None:
    assert intro_key(_perf_match(win, player), ["p0"]) == key


def test_tres_bonne_note_felicitee_meme_sans_grosse_part() -> None:
    """13/0/8 et 8,0/10, mais 32 % des kills et 22 % des dégâts : l'équipe entière a bien joué."""
    team = [
        (13, 0, 8, 28200, "JUNGLE"),
        (3, 4, 13, 25500, "TOP"),
        (3, 9, 13, 18700, "MIDDLE"),
        (19, 10, 8, 39100, "BOTTOM"),
        (3, 2, 29, 15600, "UTILITY"),
    ]
    match = _full_match(*team)
    assert _score(match, "p0") == 8.0
    assert intro_key(match, ["p0"]) == "game_won_carry"
    assert intro_key(match, ["p1"]) == "game_won_ranked"


def test_phrase_selon_la_performance_a_plusieurs() -> None:
    both = _perf_match(True, (14, 2, 6, 40000, "MIDDLE"), (14, 3, 7, 40000, "BOTTOM"))
    assert intro_key(both, ["p0", "p1"]) == "game_won_many_carry"
    # Un carry et un joueur porté : phrase générale.
    assert intro_key(_perf_match(True, CARRY, FEEDER), ["p0", "p1"]) == "game_won_many_ranked"
    assert intro_key(_perf_match(False, FEEDER, FEEDER), ["p0", "p1"]) == "game_lost_many_feed"


def test_pas_de_performance_en_arene() -> None:
    assert _perf_match(True, CARRY, queue=1700).performance(_perf_match(True, CARRY).participants[0]) is None


# ── Note de performance et pire joueur ──────────────────────
def _full_match(*players: tuple, enemies: tuple = (), **kwargs) -> Match:
    """Équipe 100 gagnante (p0…) contre équipe 200 (e0…), complétées par des joueurs moyens."""
    average = (5, 5, 6, 20000, "")
    parts = []
    for prefix, team, given in (("p", 100, players), ("e", 200, enemies)):
        for i, (k, d, a, dmg, position) in enumerate((*given, *[average] * (5 - len(given)))):
            part = make_participant(f"{prefix}{i}", team, team == 100, "Ahri", k, d, a, dmg)
            parts.append({**part, "teamPosition": position})
    return Match.from_api(make_match("EUW1_1", parts, **kwargs))


def _score(match: Match, puuid: str) -> float:
    score = match.score(match.participant(puuid))
    assert score is not None
    return score


def test_note_selon_la_partie() -> None:
    match = _full_match(CARRY, FEEDER, AVERAGE)
    assert _score(match, "p0") > 7.5
    assert _score(match, "p1") < 3
    assert 4 < _score(match, "p2") < 6.5
    perfect = _full_match((40, 0, 20, 200000, "MIDDLE"))
    assert 9 < _score(perfect, "p0") <= 10
    assert _score(_full_match(enemies=((0, 20, 0, 0, "TOP"),)), "e0") == 0


def test_note_du_support_sur_la_vision() -> None:
    match = _full_match((1, 4, 18, 6000, "UTILITY"), (1, 4, 18, 6000, "TOP"))
    support = match.participant("p0")
    warded = replace(match, participants=(replace(support, vision=80), *match.participants[1:]))
    assert _score(warded, "p0") > _score(warded, "p1")


@pytest.mark.parametrize("kwargs", [{"queue": 1700}, {"duration": 200}])
def test_pas_de_note_en_arene_ni_en_remake(kwargs) -> None:
    match = _full_match(CARRY, **kwargs)
    assert match.score(match.participants[0]) is None
    assert match.worst_player() is None


def test_pas_de_note_sans_deux_vraies_equipes() -> None:
    assert _perf_match(True, CARRY).worst_player() is None  # mode coopératif : une seule équipe
    assert Match.from_api(MATCHES["EUW1_200"]).worst_player() is None
    assert Match.from_api(make_match("EUW1_1", [])).worst_player() is None


def test_pire_joueur_jamais_un_bot() -> None:
    match = _full_match(FEEDER, enemies=((0, 15, 0, 2000, "TOP"),))
    assert match.worst_player().puuid == "e0"
    bot = replace(match.participant("e0"), puuid="BOT")
    parts = tuple(bot if p.puuid == "e0" else p for p in match.participants)
    assert replace(match, participants=parts).worst_player().puuid == "p0"


def test_place_dans_la_partie() -> None:
    match = _full_match(CARRY, FEEDER, AVERAGE)
    places = [match.place(p) for p in match.participants]
    assert sorted(places) == list(range(1, len(match.participants) + 1))  # jamais deux fois la même
    assert match.place(match.participant("p0")) == 1
    assert match.place(match.worst_player()) == len(match.participants)
    assert _full_match(CARRY, queue=1700).place(match.participants[0]) is None


def test_adversaire_au_meme_poste() -> None:
    match = _full_match((5, 5, 5, 9000, "TOP"), enemies=((0, 15, 0, 2000, "TOP"), (1, 1, 1, 1000, "JUNGLE")))
    top = match.participant("p0")
    assert match.opponent(top).puuid == "e0"
    assert match.opponent(match.participant("e0")).puuid == "p0"
    assert match.opponent(replace(top, position="")) is None  # ARAM
    assert match.opponent(replace(top, position="UTILITY")) is None
    assert replace(match, duration=200).opponent(top) is None  # remake
    bot = tuple(replace(p, puuid="BOT") if p.puuid == "e0" else p for p in match.participants)
    assert replace(match, participants=bot).opponent(top) is None


@pytest.mark.parametrize(("multi", "badges"), [(1, ["1st"]), (3, ["1st", "TRIPLE"]), (6, ["1st", "PENTA"])])
def test_badges_de_la_carte(multi, badges) -> None:
    match = _full_match(CARRY)
    player = replace(match.participants[0], largest_multi_kill=multi)
    match = replace(match, participants=(player, *match.participants[1:]))
    assert [b.text for b in game_badges(match, player, "en")] == badges
    last = match.worst_player()
    assert game_badges(match, last, "fr")[0].text == f"{len(match.participants)}e"
    assert game_badges(replace(match, duration=200), player, "en") == []


async def test_carte_avec_adversaire_et_place(monkeypatch) -> None:
    match = _full_match((9, 1, 5, 30000, "TOP"), enemies=((0, 15, 0, 2000, "TOP"),))

    async def text_and_picture(embed, name, render, *_):
        return embed, render()

    monkeypatch.setattr(cards.draw, "illustrate", text_and_picture)
    monkeypatch.setattr(cards, "draw_game", lambda picture: picture)
    embed, picture = await cards.build_game_card(match, match.participants[0], "x", lang="fr")
    assert " · 1er" in embed.description
    assert [b.text for b in picture.badges] == ["1er"]
    assert picture.opponent.kda == "0 / 15 / 0"
    assert [b.text for b in picture.opponent.badges] == ["10e"]


def test_gagner_en_etant_le_pire_joueur_c_est_se_faire_porter() -> None:
    """« C'est validé. » juste au-dessus de « Pire joueur de la game. » n'a pas de sens."""
    match = _full_match(CARRY, FEEDER)
    worst = match.worst_player()
    won = replace(
        match, participants=tuple(replace(p, win=p.team_id == worst.team_id) for p in match.participants)
    )
    won = replace(
        won,
        participants=tuple(replace(p, deaths=5) if p.puuid == worst.puuid else p for p in won.participants),
    )
    assert won.worst_player().puuid == worst.puuid
    assert intro_key(won, [worst.puuid]) == "game_won_carried"


def test_pas_de_lp_pendant_les_placements() -> None:
    match = Match.from_api(MATCHES["EUW1_300"])
    bob = PlayerRef("Bob", "EUW", PB)
    general = variants_of("game_lost", names="**Bob#EUW**")
    picker = VariantPicker()
    assert all(alert_text(match, [bob], picker, 1, lp={}) in general for _ in range(60))
    tilts = variants_of("tilt", player="Bob#EUW", count=4)
    assert all(alert_text(match, [bob], picker, 1, streaks={PB: -4}, lp={}) in tilts for _ in range(60))


def test_dodo_seulement_la_nuit() -> None:
    match = Match.from_api(MATCHES["EUW1_300"])
    bob = PlayerRef("Bob", "EUW", PB)
    bed = variants_of("tilt_night", player="Bob#EUW", count=4) - variants_of(
        "tilt", player="Bob#EUW", count=4
    )

    def texts(hour: int) -> set[str]:
        at = int(datetime(2026, 3, 4, hour, 30, tzinfo=TIMEZONE).timestamp())
        picker = VariantPicker()
        return {
            alert_text(replace(match, ended_at=at), [bob], picker, 1, streaks={PB: -4}) for _ in range(200)
        }

    assert not texts(14) & bed
    assert texts(23) & bed and texts(2) & bed


def test_pire_joueur_cite_seulement_s_il_est_suivi() -> None:
    match = _full_match(CARRY, FEEDER)
    carry, feeder = PlayerRef("Alice", "EUW", "p0"), PlayerRef("Bob", "EUW", "p1")
    assert "\n" not in alert_text(match, [carry], VariantPicker(), 1)  # un inconnu : rien
    lines = variants_of("worst_player")
    assert alert_text(match, [feeder], VariantPicker(), 1).split("\n-# ")[1] in lines
    # À plusieurs, il faut dire de qui on parle.
    line = alert_text(match, [carry, feeder], VariantPicker(), 1).split("\n-# ")[1]
    assert line.removeprefix("**Bob** : ") in lines and line.startswith("**Bob** : ")
    linked = replace(feeder, discord_id=42)
    line = alert_text(match, [carry, linked], VariantPicker(), 1).split("\n-# ")[1]
    assert line.removeprefix("<@42> : ") in lines and line.startswith("<@42> : ")
