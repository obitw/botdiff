"""Fichiers de messages à variantes (messages/<langue>/<clé>.txt) : voir messages/README.md."""

from __future__ import annotations

import string

import pytest

from i18n import LANGUAGES, MESSAGE_VARIANTS, MESSAGES_DIR, load_variants

MIN_VARIANTS = 100
MAX_LENGTH = 250


def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_chaque_situation_existe_dans_chaque_langue() -> None:
    for key, texts in MESSAGE_VARIANTS.items():
        assert set(texts) == set(LANGUAGES), key


@pytest.mark.parametrize("key", sorted(MESSAGE_VARIANTS))
def test_fichier_de_messages(key: str) -> None:
    reference = _fields(MESSAGE_VARIANTS[key]["fr"][0])
    for lang, options in MESSAGE_VARIANTS[key].items():
        where = f"messages/{lang}/{key}.txt"
        assert len(options) >= MIN_VARIANTS, f"{where} : {len(options)} formulations"
        duplicates = {text for text in options if options.count(text) > 1}
        assert not duplicates, f"{where} : doublons {duplicates}"
        assert _fields(options[0]) == reference, f"{where} : 1re ligne, paramètres ≠ version fr"
        for text in options:
            # .format() plante sur une accolade isolée : on le vérifie ici plutôt qu'en prod.
            text.format(**dict.fromkeys(reference, "x"))
            assert _fields(text) <= reference, f"{where} : paramètre inconnu dans « {text} »"
            assert len(text) <= MAX_LENGTH, f"{where} : trop long « {text} »"


def test_format_des_fichiers(tmp_path) -> None:
    (tmp_path / "fr").mkdir()
    (tmp_path / "fr" / "tilt.txt").write_text(
        "# commentaire\n🚨 {player} : {count} défaites\n\n  Deuxième   \n", encoding="utf-8"
    )
    assert load_variants(tmp_path) == {"tilt": {"fr": ("🚨 {player} : {count} défaites", "Deuxième")}}
    assert (MESSAGES_DIR / "README.md").exists()
