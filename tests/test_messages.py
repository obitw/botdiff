"""Fichiers de messages à variantes (messages/<langue>/<clé>.txt) : voir messages/README.md."""

from __future__ import annotations

import re
import string

import pytest

from embeds.match import PERFORMANCE_SUFFIXES
from i18n import (
    LANGUAGES,
    MESSAGE_VARIANTS,
    MESSAGES_DIR,
    VARIANT_FILES,
    VARIANT_MODES,
    VARIANT_MOMENTS,
    VariantPicker,
    load_variants,
    split_key,
    variant_key,
    variant_options,
)

MIN_VARIANTS = 25
MAX_LENGTH = 120
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u2793\u2795-\u27BF\u2B00-\u2BFF]")
# Phrases affichées dans une carte, ou sous une ligne qui a déjà son emoji.
WITHOUT_EMOJI = (
    "session_",
    "daily_lp_",
    "goal_set_",
    "goal_state_",
    "goal_inactive",
    "worst_player",
    "prediction_",
)
# Phrases selon la performance (embeds.match.PERFORMANCE_SUFFIXES) : elles sortent moins souvent.
MIN_PERFORMANCE_VARIANTS = 15
PERFORMANCE_KEYS = {
    f"{'game_won' if win else 'game_lost'}{many}_{suffix}"
    for (win, _), suffix in PERFORMANCE_SUFFIXES.items()
    for many in ("", "_many")
}

# Au plus une fois par jour et par serveur : pas besoin d'autant de formulations.
DAILY_KEYS = {"daily_lp_up", "daily_lp_down"}
# Situations rares : descente en division IV, adversaires, remake.
RARE_KEYS = {"rank_down_last", "game_started_versus", "game_remake"}
# Une phrase courte après les votes, et plusieurs situations par partie.
PREDICTION_KEYS = {key for key in MESSAGE_VARIANTS if key.startswith("prediction_")}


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
        base, contexts = split_key(key)
        fewer = base in PERFORMANCE_KEYS | DAILY_KEYS | RARE_KEYS | PREDICTION_KEYS or "arena" in contexts
        minimum = MIN_PERFORMANCE_VARIANTS if fewer else MIN_VARIANTS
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
    # Le bilan LP du jour ne parle que de classée.
    if key.endswith("_ranked") or split_key(key)[0] in DAILY_KEYS:
        return False
    return (
        key in PERFORMANCE_KEYS | PREDICTION_KEYS
        or key == "worst_player"
        or any(context in VARIANT_MODES + VARIANT_MOMENTS for context in split_key(key)[1])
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


def test_pire_joueur_toujours_explicite() -> None:
    for lang, start in (("fr", "Pire joueur de la game."), ("en", "Worst player of the game.")):
        assert all(text.startswith(start) for text in MESSAGE_VARIANTS["worst_player"][lang])


def test_l_arene_n_utilise_que_ses_phrases(tmp_path) -> None:
    (tmp_path / "fr").mkdir()
    (tmp_path / "fr" / "tilt.txt").write_text("L'équipe d'en face dit merci\n", encoding="utf-8")
    (tmp_path / "fr" / "tilt_arena.txt").write_text("Augment diff\n", encoding="utf-8")
    assert load_variants(tmp_path)["tilt_arena"]["fr"] == ("Augment diff",)


def test_contextes_cumules() -> None:
    key = variant_key("game_started", "ranked", None, "again", "night")
    assert key == "game_started_ranked_again"  # pas de phrase de nuit pour ce message
    assert split_key(key) == ("game_started", ["ranked", "again"])
    assert variant_options("fr", key) == (
        VARIANT_FILES["game_started"]["fr"]
        + VARIANT_FILES["game_started_ranked"]["fr"]
        + VARIANT_FILES["game_started_again"]["fr"]
    )
    assert split_key("rank_down_last") == ("rank_down_last", [])


def test_pas_de_repetition_d_un_contexte_a_l_autre() -> None:
    picker = VariantPicker()
    for _ in range(50):
        first = picker.pick(1, "fr", "game_started_again", names="A")
        assert picker.pick(1, "fr", "game_started_again_losing", names="A") != first


# Mots vrais seulement dans un contexte connu → fichiers où ils ont leur place.
TIME_OF_DAY = r"soir[ée]*\b|\bdodo\b|dormir|demain, |tonight|all night|evening|bedtime|go to (bed|sleep)"
CONTEXT_WORDS = {
    TIME_OF_DAY: "night",
    r"^🎮.*(\brelance|\bqueuent? encore|requeue|queued again|last one|« la dernière »)": "again",
    r"warm-up": "first",
}


@pytest.mark.parametrize(
    "key", sorted(k for k in VARIANT_FILES if k.startswith(("game_", "session_", "tilt")))
)
def test_phrases_vraies_dans_tous_les_cas(key: str) -> None:
    """« Il relance » sur une première partie, « va dormir » à 14 h : à écrire dans le fichier du contexte."""
    contexts = split_key(key)[1]
    # « Requeue ? » après une partie est un conseil, pas une affirmation.
    started = key.startswith("game_started")
    for lang, options in VARIANT_FILES[key].items():
        for text in options:
            for words, context in CONTEXT_WORDS.items():
                if context != "night" and not started:
                    continue
                allowed = {context, "losing", "winning"} if context == "again" else {context}
                if not allowed & set(contexts):
                    assert not re.search(words, text, re.I), (
                        f"messages/{lang}/{key}.txt : « {text} » → _{context}"
                    )


def test_tilt_ne_pretend_pas_que_tout_etait_classe() -> None:
    """La série compte aussi les normales : seule la dernière partie est sûrement une classée."""
    for options in VARIANT_FILES["tilt_ranked"].values():
        assert not any("ranked" in text for text in options)
