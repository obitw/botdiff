"""Calcule la version du bot à déployer, d'après les titres des changements depuis la dernière version.

Lancé par le workflow de déploiement :
    python .github/scripts/release.py [--notes FICHIER]

Les versions sont les tags git « vX.Y.Z ». Depuis le dernier tag, le préfixe de chaque titre
(pull request mergée ou commit poussé directement) décide du numéro suivant :
    « feat!: … » (ou tout préfixe suivi de « ! »)  → X+1.0.0  (changement incompatible)
    « feat: … »                                  → X.Y+1.0
    « fix: … », « perf: … », sans préfixe…       → X.Y.Z+1
    « docs: », « test: », « ci: », « chore: »…  → pas de nouvelle version
Sans aucun tag, la première version est 1.0.0.

Affiche la version et, dans GitHub Actions, écrit les sorties « version » (« 1.4.2 ») et
« release » (« true » s'il faut créer le tag et la release). --notes écrit les notes de la release.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess

from announce import changes, format_line

FIRST_VERSION = (1, 0, 0)
PREFIX = re.compile(r"^(?P<type>\w+)(\([^)]*\))?(?P<breaking>!)?:")
NO_RELEASE = {"docs", "test", "ci", "chore", "style", "build"}
MAJOR, MINOR, PATCH, NONE = 3, 2, 1, 0


def bump_level(title: str) -> int:
    match = PREFIX.match(title)
    if not match:
        return PATCH
    if match["breaking"]:
        return MAJOR
    kind = match["type"].lower()
    if kind == "feat":
        return MINOR
    return NONE if kind in NO_RELEASE else PATCH


def next_version(current: tuple[int, int, int], titles: list[str]) -> tuple[int, int, int]:
    major, minor, patch = current
    level = max((bump_level(title) for title in titles), default=NONE)
    if level == MAJOR:
        return (major + 1, 0, 0)
    if level == MINOR:
        return (major, minor + 1, 0)
    if level == PATCH:
        return (major, minor, patch + 1)
    return current


def parse_tag(tag: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in tag.removeprefix("v").split("."))
    return (major, minor, patch)


def last_tag() -> str | None:
    result = subprocess.run(
        ["git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*.[0-9]*.[0-9]*", "HEAD"],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--notes", help="fichier où écrire les notes de la release")
    args = parser.parse_args()

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    tag = last_tag()
    if tag is None:
        version, entries = FIRST_VERSION, [("Première version versionnée de BotDiff", None)]
    else:
        entries = changes(tag, head)
        version = next_version(parse_tag(tag), [title for title, _ in entries])
    release = tag is None or version != parse_tag(tag)
    text = ".".join(map(str, version))
    print(f"Version {text}" + (" (nouvelle)" if release else ""))

    if args.notes:
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        with open(args.notes, "w") as notes:
            notes.write("\n".join(format_line(title, number, repo) for title, number in entries) + "\n")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            out.write(f"version={text}\nrelease={'true' if release else 'false'}\n")


if __name__ == "__main__":
    main()
