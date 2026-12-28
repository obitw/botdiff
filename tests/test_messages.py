"""Fichiers de messages à variantes (messages/<langue>/<clé>.txt) : voir messages/README.md."""

from __future__ import annotations

import re
import string

import pytest

from embeds.match import PERFORMANCE_SUFFIXES
from i18n import LANGUAGES, MESSAGE_VARIANTS, MESSAGES_DIR, RECALLS, VARIANT_MODES, load_variants, recall

MIN_VARIANTS = 50
MAX_LENGTH = 120
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u2793\u2795-\u27BF\u2B00-\u2BFF]")
# Phrases affichées dans une carte, ou sous une ligne qui a déjà son emoji.
WITHOUT_EMOJI = ("session_", "daily_lp_", "goal_set_", "goal_state_", "goal_inactive", "worst_player")
# Phrases selon la performance (embeds.match.PERFORMANCE_SUFFIXES) : elles sortent moins souvent.
MIN_PERFORMANCE_VARIANTS = 15
PERFORMANCE_KEYS = {
    f"{'game_won' if win else 'game_lost'}{many}_{suffix}"
    for (win, _), suffix in PERFORMANCE_SUFFIXES.items()
    for many in ("", "_many")
}

# Au plus une fois par jour et par serveur : pas besoin d'autant de formulations.
DAILY_KEYS = {"daily_lp_up", "daily_lp_down"}
# Situations rares : descente en division IV.
RARE_KEYS = {"rank_down_last"}


def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_phrases_pour_chaque_performance() -> None:
    assert set(MESSAGE_VARIANTS) >= PERFORMANCE_KEYS


def test_chaque_situation_existe_dans_chaque_langue() -> None:
    for key, texts in MESSAGE_VARIANTS.items():
        assert set(texts) == set(LANGUAGES), key


@pytest.mark.parametrize("key", sorted(MESSAGE_VARIANTS))
def test_fichier_de_messages(key: str) -> None:
    reference = _fields(MESSAGE_VARIANTS[key]["fr"][0])
    for lang, options in MESSAGE_VARIANTS[key].items():
        where = f"messages/{lang}/{key}.txt"
        minimum = (
            MIN_PERFORMANCE_VARIANTS if key in PERFORMANCE_KEYS | DAILY_KEYS | RARE_KEYS else MIN_VARIANTS
        )
        assert len(options) >= minimum, f"{where} : {len(options)} formulations"
        duplicates = {text for text in options if options.count(text) > 1}
        assert not duplicates, f"{where} : doublons {duplicates}"
        assert _fields(options[0]) == reference, f"{where} : 1re ligne, paramètres ≠ version fr"
        for text in options:
            # .format() plante sur une accolade isolée : on le vérifie ici plutôt qu'en prod.
            text.format(**dict.fromkeys(reference, "x"))
            assert _fields(text) <= reference, f"{where} : paramètre inconnu dans « {text} »"
            assert len(text) <= MAX_LENGTH, f"{where} : trop long « {text} »"
            emojis = len(EMOJI.findall(text))
            assert emojis <= (0 if key.startswith(WITHOUT_EMOJI) else 1), f"{where} : emojis « {text} »"


def test_format_des_fichiers(tmp_path) -> None:
    (tmp_path / "fr").mkdir()
    (tmp_path / "fr" / "tilt.txt").write_text(
        "# commentaire\n🚨 {player} : {count} défaites\n\n  Deuxième   \n", encoding="utf-8"
    )
    assert load_variants(tmp_path) == {"tilt": {"fr": ("🚨 {player} : {count} défaites", "Deuxième")}}
    assert (MESSAGES_DIR / "README.md").exists()


def test_formulations_d_un_mode_ajoutees_aux_autres(tmp_path) -> None:
    (tmp_path / "fr").mkdir()
    (tmp_path / "fr" / "tilt.txt").write_text("A\nB\n", encoding="utf-8")
    (tmp_path / "fr" / "tilt_ranked.txt").write_text("C\n", encoding="utf-8")
    (tmp_path / "fr" / "tilt_aram.txt").write_text("D\n", encoding="utf-8")
    variants = load_variants(tmp_path)
    assert variants["tilt"]["fr"] == ("A", "B")
    assert variants["tilt_ranked"]["fr"] == ("A", "B", "C")
    assert variants["tilt_aram"]["fr"] == ("A", "B", "D")


def _played_outside_ranked(key: str) -> bool:
    """Formulations qui sortent hors classée : celles d'un message découpé par mode, sauf `_ranked`."""
    if key.endswith("_ranked"):
        return False
    return (
        key in PERFORMANCE_KEYS
        or key == "worst_player"
        or key.endswith(("_aram", "_arena"))
        or any(f"{key}_{mode}" in MESSAGE_VARIANTS for mode in VARIANT_MODES)
    )


@pytest.mark.parametrize("key", sorted(k for k in MESSAGE_VARIANTS if _played_outside_ranked(k)))
def test_pas_de_classee_hors_fichiers_ranked(key: str) -> None:
    """Les formulations générales (et celles de l'ARAM, de l'Arène) sortent hors classée : pas de LP."""
    for lang, options in MESSAGE_VARIANTS[key].items():
        for text in options:
            assert not re.search(r"\bLP\b|ranked|class[ée]e|ladder|elo hell|\bclimb\b", text, re.I), (
                f"messages/{lang}/{key}.txt : « {text} » → {key.split('_')[0]}…_ranked.txt"
            )


# ── Rappels de l'alerte de début (recalls_<langue>.txt) ─────
@pytest.mark.parametrize("lang", LANGUAGES)
def test_rappels(lang: str) -> None:
    starts = {
        text
        for key, texts in MESSAGE_VARIANTS.items()
        if key.startswith("game_started")
        for text in texts[lang]
    }
    # Chaque rappel sert : une phrase de début au moins le choisit (le premier morceau trouvé gagne).
    used = {next((start for start, *_ in RECALLS[lang] if start in text), None) for text in starts}
    assert {start for start, *_ in RECALLS[lang]} == used - {None}
    for _, *lines in RECALLS[lang]:
        for text in lines:
            assert _fields(text) <= {"deaths"} and len(text) <= 80 and not EMOJI.search(text), text
            assert not re.search(r"\bLP\b|ranked|class[ée]e|ladder", text, re.I), text


def test_rappel_selon_le_resultat() -> None:
    start = "🎮 **Alice#EUW** est en game. Les paris sont ouverts."
    assert recall("fr", start, False, 3) == "J'espère que vous avez parié sur sa défaite."
    assert recall("fr", "🎮 **A**, **B** sont en jeu. Les paris sont ouverts.", False, 3) == (
        "J'espère que vous avez parié sur leur défaite."
    )
    assert "11" in recall("fr", "🎮 **Alice#EUW** est en partie. On compte les morts à la fin.", False, 11)
    assert recall("fr", "🎮 **Alice#EUW** lance une partie !", True, 0) == ""
