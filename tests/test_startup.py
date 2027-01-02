"""Le bot charge ses extensions et enregistre ses commandes comme au démarrage."""

from __future__ import annotations

from bot import EXTENSIONS


async def test_chargement_des_extensions(bot) -> None:
    for ext in EXTENSIONS:
        await bot.load_extension(ext)
    try:
        assert set(bot.cogs) == {
            "TrackingCog",
            "CommandsCog",
            "MentionCog",
            "BackupCog",
            "GuildLogCog",
            "YearCog",
        }
        names = sorted(c.name for c in bot.tree.get_commands())
        assert names == [
            "add",
            "champion",
            "compare",
            "goal",
            "help",
            "history",
            "language",
            "leaderboard",
            "list",
            "profile",
            "pronos",
            "recap",
            "remove",
            "settings",
            "setup_channel",
            "setup_panel",
            "test_alert",
            "unlink",
        ]
        assert bot.get_cog("TrackingCog").check_matches.is_running()
        assert bot.get_cog("TrackingCog").weekly_recap.is_running()
        assert bot.get_cog("TrackingCog").goal_reminder.is_running()
    finally:
        for ext in EXTENSIONS:
            await bot.unload_extension(ext)
    assert not bot.cogs
