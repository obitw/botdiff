"""Lecture de la configuration au démarrage (sans lancer le bot)."""

from __future__ import annotations

import pytest

import main


@pytest.fixture
def started(monkeypatch):
    """Lance main() en interceptant la création du client Riot et bot.run."""
    created = {}

    class FakeRiot:
        def __init__(self, api_key, region, rate_limits, disk=None, platform="euw1"):
            created.update(region=region, rate_limits=rate_limits, platform=platform)

    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setattr(main, "RiotAPI", FakeRiot)
    monkeypatch.setattr(main, "Database", lambda: None)
    monkeypatch.setattr(main, "DiskCache", lambda path: None)
    monkeypatch.setattr(main.images, "configure_disk_cache", lambda directory: None)
    monkeypatch.setattr(
        main.BotDiff, "run", lambda self, *a, **k: created.update(max_players=self.max_players)
    )
    monkeypatch.setenv("DISCORD_TOKEN", "t")
    monkeypatch.setenv("RIOT_API_KEY", "k")
    for var in ("RIOT_PLATFORM", "RIOT_REGION", "RIOT_RATE_LIMITS", "MAX_PLAYERS_PER_GUILD"):
        monkeypatch.delenv(var, raising=False)
    return created


def test_par_defaut_euw(started) -> None:
    main.main()
    assert started["platform"] == "euw1" and started["region"] == "europe"


def test_region_deduite_du_serveur(started, monkeypatch) -> None:
    monkeypatch.setenv("RIOT_PLATFORM", "NA1")
    main.main()
    assert started["platform"] == "na1" and started["region"] == "americas"


def test_region_explicite_prioritaire(started, monkeypatch) -> None:
    monkeypatch.setenv("RIOT_PLATFORM", "euw1")
    monkeypatch.setenv("RIOT_REGION", "americas")
    main.main()
    assert started["region"] == "americas"


def test_serveur_inconnu(started, monkeypatch) -> None:
    monkeypatch.setenv("RIOT_PLATFORM", "euw")
    with pytest.raises(SystemExit, match="RIOT_PLATFORM invalide"):
        main.main()


def test_sans_intent_message_content_le_bot_demarre_quand_meme(started, monkeypatch) -> None:
    import discord

    attempts = []

    def run(self, *args, **kwargs):
        attempts.append(self.intents.message_content)
        if self.intents.message_content:
            raise discord.PrivilegedIntentsRequired(None)

    monkeypatch.setattr(main.BotDiff, "run", run)
    main.main()
    assert attempts == [True, False]


@pytest.mark.parametrize(("value", "expected"), [(None, 25), ("", 25), ("100", 100), ("0", 0)])
def test_limite_de_joueurs(started, monkeypatch, value, expected) -> None:
    if value is not None:
        monkeypatch.setenv("MAX_PLAYERS_PER_GUILD", value)
    main.main()
    assert started["max_players"] == expected


@pytest.mark.parametrize("value", ["beaucoup", "-1", "2.5"])
def test_limite_de_joueurs_invalide(started, monkeypatch, value) -> None:
    monkeypatch.setenv("MAX_PLAYERS_PER_GUILD", value)
    with pytest.raises(SystemExit, match="MAX_PLAYERS_PER_GUILD invalide"):
        main.main()
