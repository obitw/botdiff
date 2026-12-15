"""Tests des modèles, de la logique de rang et du cache d'images."""

from __future__ import annotations

import pytest
from PIL import Image

import embeds.images as images
from embeds.cards import build_game_card
from embeds.match import intro_key
from models import Match, PlayerRef, match_sort_key
from ranks import Rank, detect_rank_change, find_solo_queue, rank_value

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
    # Équipes opposées : une gagne, l'autre perd → phrase neutre.
    assert key("EUW1_100", PA, PB) == "game_finished_many_ranked"
    assert key("EUW1_250", PB) == "game_finished_ranked"  # remake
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
    ],
)
def test_messages_de_changement(old, new, key) -> None:
    change = detect_rank_change(ALICE, old, new)
    assert change.key == key
    params = {"name": "**Alice#EUW**", "old": old.label, "new": new.label}
    expected = variants_of(key, **params)
    # Toutes les formulations sont atteignables, et toutes citent le nouveau rang.
    assert {change.message(index=i) for i in range(len(expected))} == expected
    assert all(f"**{new.label}**" in text for text in expected)


def test_banniere_seulement_si_le_tier_change() -> None:
    assert detect_rank_change(ALICE, Rank("GOLD", "II"), Rank("GOLD", "I")).banner() is None
    banner = detect_rank_change(ALICE, Rank("GOLD", "I"), Rank("PLATINUM", "IV")).banner()
    img = Image.open(banner)
    assert img.format == "PNG" and img.width > 400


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

    assert lp_line(Rank("GOLD", "II", 90), Rank("GOLD", "I", 12)) == "📈 **+22 LP**  •  Gold I (12 LP)\n"
    assert lp_line(Rank("GOLD", "IV", 10), Rank("SILVER", "I", 85)) == "📉 **−25 LP**  •  Silver I (85 LP)\n"
    assert (
        lp_line(Rank("DIAMOND", "I", 90), Rank("MASTER", "I", 15)) == "📈 **+25 LP**  •  Master I (15 LP)\n"
    )
    assert lp_line(Rank("MASTER", "I", 400), Rank("GRANDMASTER", "I", 420)) == (
        "📈 **+20 LP**  •  Grandmaster I (420 LP)\n"
    )
    # Ancien LP inconnu (joueur suivi avant la mise à jour) : rang seul.
    assert lp_line(Rank("GOLD", "I"), Rank("GOLD", "I", 12)) == "🏅 Gold I (12 LP)\n"
    assert lp_line(None, Rank("GOLD", "I", 12)) == "🏅 Gold I (12 LP)\n"


# ── Poste sur la carte ──────────────────────────────────────
async def _card(position: str) -> tuple[str, Image.Image]:
    """URL de la vignette et bandeau d'une carte."""
    raw = make_match("EUW1_1", [{**make_participant(PA, 100, True), "teamPosition": position}])
    match = Match.from_api(raw)
    embed, file = await build_game_card(match, match.participants[0], "x.png")
    return embed.thumbnail.url, Image.open(file.fp)


@pytest.mark.parametrize("position", ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"])
async def test_poste_centre_sous_le_champion(position) -> None:
    _, without = await _card("")
    thumbnail, strip = await _card(position)
    assert thumbnail.endswith("/img/champion/Ahri.png")  # image du champion inchangée
    # Bandeau affiché sur 400 px, vignette de 80 px alignée à droite : même axe vertical.
    left, _, right, _ = strip.crop((without.width, 0, *strip.size)).getbbox()
    center = without.width + (left + right) / 2
    assert center * 400 / strip.width == pytest.approx(360, abs=1)


async def test_pas_de_poste_sur_la_carte() -> None:
    _, without = await _card("")  # ARAM, Arène
    _, invalid = await _card("Invalid")
    assert without.size == invalid.size == (440, 48)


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


def test_phrase_selon_la_performance_a_plusieurs() -> None:
    both = _perf_match(True, (14, 2, 6, 40000, "MIDDLE"), (14, 3, 7, 40000, "BOTTOM"))
    assert intro_key(both, ["p0", "p1"]) == "game_won_many_carry"
    # Un carry et un joueur porté : phrase générale.
    assert intro_key(_perf_match(True, CARRY, FEEDER), ["p0", "p1"]) == "game_won_many_ranked"
    assert intro_key(_perf_match(False, FEEDER, FEEDER), ["p0", "p1"]) == "game_lost_many_feed"


def test_pas_de_performance_en_arene() -> None:
    assert _perf_match(True, CARRY, queue=1700).performance(_perf_match(True, CARRY).participants[0]) is None
