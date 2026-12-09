"""Version du bot : numéro suivant d'après les titres (.github/scripts/release.py) et fichier VERSION."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".github" / "scripts"))

import release  # noqa: E402

from version import read_version  # noqa: E402


@pytest.mark.parametrize(
    ("titles", "expected"),
    [
        (["fix: rang mal affiché"], (1, 4, 3)),
        (["perf: cache des icônes"], (1, 4, 3)),
        (["Correction sans préfixe"], (1, 4, 3)),
        (["feat: récompenses"], (1, 5, 0)),
        (["fix: a", "feat(classement): b", "docs: c"], (1, 5, 0)),
        (["feat!: nouvelle base"], (2, 0, 0)),
        (["fix(api)!: format"], (2, 0, 0)),
        (["docs: README", "ci: cache pip", "test: x", "chore: y"], (1, 4, 2)),
        ([], (1, 4, 2)),
    ],
)
def test_version_suivante(titles, expected) -> None:
    assert release.next_version((1, 4, 2), titles) == expected


def test_lecture_du_tag() -> None:
    assert release.parse_tag("v1.10.3") == (1, 10, 3)


def test_version_lue_dans_le_fichier(tmp_path) -> None:
    path = tmp_path / "VERSION"
    path.write_text("1.4.2\n")
    assert read_version(path) == "1.4.2"


def test_sans_fichier_version_dev(tmp_path) -> None:
    assert read_version(tmp_path / "VERSION") == "dev"
