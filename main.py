"""Point d'entrée de BotDiff : lit la configuration et lance le bot."""

from __future__ import annotations

import logging
import os
import sys

import discord
from dotenv import load_dotenv

from bot import DEFAULT_MAX_PLAYERS, BotDiff
from database import DATA_DIR, Database
from disk_cache import DiskCache
from embeds import images
from riot_api import DEFAULT_RATE_LIMITS, RiotAPI, parse_rate_limits, region_for_platform
from version import DEV, read_version


def main() -> None:
    load_dotenv()

    discord_token = os.getenv("DISCORD_TOKEN")
    riot_api_key = os.getenv("RIOT_API_KEY")
    if not discord_token:
        sys.exit("Variable d'environnement DISCORD_TOKEN manquante.")
    if not riot_api_key:
        sys.exit("Variable d'environnement RIOT_API_KEY manquante.")

    platform = os.getenv("RIOT_PLATFORM", "euw1").lower()
    region = os.getenv("RIOT_REGION")  # facultatif : déduit du serveur
    if not region:
        try:
            region = region_for_platform(platform)
        except ValueError as exc:
            sys.exit(f"RIOT_PLATFORM invalide : {exc}")

    rate_limits = DEFAULT_RATE_LIMITS
    if spec := os.getenv("RIOT_RATE_LIMITS"):
        try:
            rate_limits = parse_rate_limits(spec)
        except ValueError:
            sys.exit(f"RIOT_RATE_LIMITS invalide : {spec!r} (format attendu : 20:1,100:120)")

    max_players = DEFAULT_MAX_PLAYERS
    if raw := os.getenv("MAX_PLAYERS_PER_GUILD", "").strip():
        if not raw.isdecimal():
            sys.exit(f"MAX_PLAYERS_PER_GUILD invalide : {raw!r} (nombre attendu, 0 = sans limite)")
        max_players = int(raw)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )

    # Cache disque (parties, comptes, moyennes, icônes) : à part de botdiff.db, peut être supprimé sans risque.
    images.configure_disk_cache(DATA_DIR / "cache" / "images")

    version = read_version()
    # Statut du bot sur Discord : sa version (« v1.4.2 »), sauf hors déploiement.
    activity = discord.CustomActivity(name=f"v{version}") if version != DEV else None

    def run(message_content: bool) -> None:
        disk = DiskCache(DATA_DIR / "cache.db")
        riot = RiotAPI(
            api_key=riot_api_key,
            region=region,
            rate_limits=rate_limits,
            disk=disk,
            platform=platform,
        )
        bot = BotDiff(
            riot_api=riot,
            db=Database(),
            message_content=message_content,
            disk=disk,
            max_players=max_players,
            activity=activity,
        )
        bot.run(discord_token, log_handler=None)

    logging.info("Démarrage de BotDiff %s (serveur par défaut %s, région %s)…", version, platform, region)
    try:
        run(message_content=True)
    except discord.PrivilegedIntentsRequired:
        # Sans l'intent « Message Content », le bot tourne quand même, sans les commandes « $ ».
        logging.error(
            "Intent Message Content non activé sur le portail développeur Discord :"
            " commandes « $ » désactivées, seules les commandes slash marchent."
        )
        run(message_content=False)


if __name__ == "__main__":
    main()
