"""Annonce une mise à jour du bot dans le salon #github, via un webhook Discord.

Lancé par le workflow de déploiement, après un déploiement réussi :
    python .github/scripts/announce.py <sha avant> <sha après>

Liste les changements arrivés sur main entre les deux commits : le titre de chaque
pull request mergée, ou le message de chaque commit poussé directement.

Variables d'environnement :
    DISCORD_NEWS_WEBHOOK  URL du webhook du salon (sans elle, rien n'est envoyé)
    GITHUB_REPOSITORY     owner/dépôt, pour les liens (fourni par GitHub Actions)
    BOTDIFF_VERSION       version déployée (« 1.4.2 », voir release.py) ; à défaut, le hash du commit
    ANNOUNCE_DRY_RUN=1        affiche le message au lieu de l'envoyer
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request

EMBED_COLOR = 0x5865F2
MAX_DESCRIPTION = 4000  # Discord : 4096 caractères au plus

# Type de changement (préfixe des titres : « feat: … ») → emoji.
TYPE_EMOJIS = {
    "feat": "✨",
    "fix": "🐛",
    "perf": "⚡",
    "refactor": "♻️",
    "docs": "📝",
    "test": "🧪",
    "ci": "⚙️",
    "chore": "🔧",
}
PREFIX = re.compile(r"^(?P<type>\w+)(\([^)]*\))?!?:\s*")
MERGE = re.compile(r"^Merge pull request #(?P<number>\d+) ")
NULL_SHA = "0" * 40


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def changes(before: str, after: str) -> list[tuple[str, int | None]]:
    """(titre, numéro de PR) de chaque changement, du plus ancien au plus récent."""
    if before == NULL_SHA or not before:
        revs = [after]
    else:
        revs = git("rev-list", "--first-parent", "--reverse", f"{before}..{after}").split()
    result = []
    for rev in revs:
        subject, _, body = git("show", "-s", "--format=%s%n%b", rev).partition("\n")
        if match := MERGE.match(subject):
            title = body.strip().splitlines()[0] if body.strip() else subject
            result.append((title, int(match["number"])))
        elif not subject.startswith("Merge "):
            result.append((subject, None))
    return result


def format_line(title: str, number: int | None, repo: str) -> str:
    emoji = "🔹"
    if match := PREFIX.match(title):
        emoji = TYPE_EMOJIS.get(match["type"].lower(), emoji)
        title = title[match.end() :]
    title = title[:1].upper() + title[1:]
    if number is not None and repo:
        title += f" ([#{number}](https://github.com/{repo}/pull/{number}))"
    return f"{emoji} {title}"


def build_payload(lines: list[str], after: str, version: str | None = None) -> dict:
    description = ""
    for i, line in enumerate(lines):
        if len(description) + len(line) + 1 > MAX_DESCRIPTION:
            description += f"… et {len(lines) - i} autre(s) changement(s)"
            break
        description += line + "\n"
    return {
        "allowed_mentions": {"parse": []},
        "embeds": [
            {
                "title": "🆕 Mise à jour du bot",
                "description": description.strip(),
                "color": EMBED_COLOR,
                "footer": {"text": f"Version {version or after[:7]}"},
            }
        ],
    }


def main(before: str, after: str) -> None:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    lines = [format_line(title, number, repo) for title, number in changes(before, after)]
    if not lines:
        print("Aucun changement à annoncer.")
        return
    payload = build_payload(lines, after, os.environ.get("BOTDIFF_VERSION"))
    if os.environ.get("ANNOUNCE_DRY_RUN"):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    webhook = os.environ.get("DISCORD_NEWS_WEBHOOK")
    if not webhook:
        print("DISCORD_NEWS_WEBHOOK absent : annonce ignorée.")
        return
    request = urllib.request.Request(
        webhook,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "botdiff-announce"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        print(f"Annonce envoyée ({response.status}).")


if __name__ == "__main__":
    main(*sys.argv[1:3])
