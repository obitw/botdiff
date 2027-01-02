"""Boucle de suivi : détecte les parties terminées et poste les alertes."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from datetime import time as dtime
from itertools import takewhile
from typing import TYPE_CHECKING, Any

import discord
from discord.ext import commands, tasks

from daily_lp import compute_day, day_bounds
from database import Database, GameStats, TrackedPlayer
from embeds.alerts import Cards, build_goal_reached_card, build_rank_change_card
from embeds.daily_lp import build_daily_lp_card
from embeds.goals import build_goals_card
from embeds.leaderboard import build_week_cards
from embeds.live import build_live_card, live_key
from embeds.match import alert_text, build_match_embed
from embeds.message import card_message
from embeds.predictions import prediction_result_text, prediction_view
from embeds.session import build_session_card
from goals import Goal, GoalStatus, State, evaluate, player_rank, target_label, total_lp
from i18n import DEFAULT_LANGUAGE, t
from leaderboard import TIMEZONE, Week, counts_for_leaderboard
from models import QUEUE_RANKED_FLEX, QUEUE_RANKED_SOLO, LiveGame, Match, match_sort_key
from predictions import predictable_teams, winning_team
from ranks import (
    LpChange,
    Rank,
    RankChange,
    detect_rank_change,
    rank_from_total,
    ranks_from_entries,
    short_label,
)
from riot_api import RiotAPIError
from seasons import (
    SEASON,
    SEASON_END,
    SEASON_FORGOTTEN,
    SEASON_SAVE_UNTIL,
    is_newer_season,
    season_reset,
)
from sessions import SESSION_GAP, finished_sessions, worth_a_recap
from webhooks import Sender

if TYPE_CHECKING:
    from bot import BotDiff

from audit import log_event  # noqa: E402

logger = logging.getLogger("botdiff.tracking")

CHECK_INTERVAL_MINUTES = 2
RECENT_MATCH_COUNT = 5
RESTART_DELAY_SECONDS = 30
# En partie depuis plus longtemps que ça : pas de nouvelle partie terminée possible, on ne demande
# pas l'historique. Avant, on le demande encore : Riot met quelques minutes à publier la partie
# précédente (joueur qui relance tout de suite).
MID_GAME_SKIP_SECONDS = 10 * 60
# Joueur pas en partie : son historique n'est redemandé que s'il vient de jouer (Riot met quelques
# minutes à publier la partie), et sinon au plus toutes les IDLE_RECHECK_SECONDS, au cas où une partie
# aurait échappé à Spectator (partie très courte, Spectator en panne). Environ deux fois moins de
# requêtes pour les joueurs qui ne jouent pas, qui sont la majorité à chaque cycle.
RECENT_GAME_WINDOW_SECONDS = 15 * 60
IDLE_RECHECK_SECONDS = 10 * 60
# Riot ID relu par PUUID une fois par jour (pseudo ou tag changé par le joueur) ; les parties
# détectées le donnent aussi, sans requête. Quelques comptes par cycle, pour ne pas tout redemander
# d'un coup au démarrage.
RIOT_ID_REFRESH_SECONDS = 24 * 3600
RIOT_ID_REFRESH_PER_CYCLE = 5
# Récap du classement de la semaine écoulée, chaque lundi à cette heure.
# Phrase de l'alerte de début de partie : au-delà de cette pause, c'est la première partie ; en dessous de
# SESSION_GAP, « ça relance ». Entre les deux, on ne dit rien.
FIRST_GAME_GAP = 6 * 3600
LOSING_STREAK, WINNING_STREAK = -2, 3

WEEKLY_RECAP_TIME = dtime(hour=10, tzinfo=TIMEZONE)
# Point quotidien sur les objectifs de rang.
GOAL_REMINDER_TIME = dtime(hour=19, tzinfo=TIMEZONE)

# Bilan LP de la veille. Un peu après minuit : Riot met quelques minutes à publier une partie finie à 23 h 59.
DAILY_LP_TIME = dtime(hour=0, minute=15, tzinfo=TIMEZONE)


# Rang de fin de saison, relevé toutes les heures : il peut baisser sans partie jouée (decay). Une pause entre
# deux comptes, pour laisser la place aux alertes.
SEASON_SAVE_HOURS = 1
SEASON_SAVE_PAUSE_S = 3


@dataclass
class RankedGames:
    """Classées d'un joueur dans une file pendant un cycle."""

    player: TrackedPlayer
    champion: str | None  # de la dernière partie, pour l'image des alertes de rang
    count: int


type RankedPlayers = dict[tuple[str, int], RankedGames]  # par (PUUID, file)


class PlayerActivity:
    """Ce que la boucle sait de chaque joueur d'un cycle à l'autre (en mémoire : perdu au redémarrage,
    ce qui revient juste à tout redemander au premier cycle)."""

    def __init__(self) -> None:
        self.last_in_game: dict[str, float] = {}
        self.ids_checked: dict[str, float] = {}
        self.riot_id_checked: dict[str, float] = {}
        # Dernière partie terminée (match, fin), tous modes : la base ne garde ni l'ARAM ni l'Arène.
        self.last_game: dict[str, tuple[str, int]] = {}

    def riot_id_due(self, puuid: str, now: float) -> bool:
        return now - self.riot_id_checked.get(puuid, -math.inf) >= RIOT_ID_REFRESH_SECONDS

    def should_check_ids(self, puuid: str, now: float) -> bool:
        recently_played = now - self.last_in_game.get(puuid, -math.inf) < RECENT_GAME_WINDOW_SECONDS
        stale = now - self.ids_checked.get(puuid, -math.inf) >= IDLE_RECHECK_SECONDS
        return recently_played or stale

    def game_found(self, puuid: str) -> None:
        """Nouvelle partie trouvée : plus besoin de guetter sa publication."""
        self.last_in_game.pop(puuid, None)


class CycleCache:
    """Mémorise les réponses Riot pendant un cycle.

    Un joueur suivi sur plusieurs serveurs, ou un match partagé entre plusieurs
    serveurs, n'est demandé qu'une seule fois. Les erreurs sont aussi mémorisées.
    """

    def __init__(
        self, bot: BotDiff, now: float | None = None, activity: PlayerActivity | None = None
    ) -> None:
        self.bot = bot
        self.now = time.time() if now is None else now
        self.activity = activity or PlayerActivity()
        self._results: dict[tuple[str, str], asyncio.Future[Any]] = {}
        # Panne côté Riot (5xx, réseau) sur Spectator : un seul log par cycle, pas un par joueur.
        self.live_outages: dict[str, int] = {}

    async def _get(self, key: tuple[str, str], fetch: Callable[[], Awaitable[Any]]) -> Any:
        if key not in self._results:
            self._results[key] = asyncio.ensure_future(fetch())
        return await asyncio.shield(self._results[key])

    async def match_ids(self, puuid: str) -> list[str]:
        """Derniers matchs du joueur ; liste vide (sans requête) s'il est en pleine partie."""

        async def fetch() -> list[str]:
            try:
                game = await self.active_game(puuid)
            except RiotAPIError:
                game, known = None, False  # on ne sait pas : on demande l'historique
            else:
                known = True
            if game is not None:
                self.activity.last_in_game[puuid] = self.now
                if game.started_at is not None and self.now - game.started_at >= MID_GAME_SKIP_SECONDS:
                    return []  # en pleine partie : pas de nouvelle partie terminée possible
            elif known and not self.activity.should_check_ids(puuid, self.now):
                return []  # ne joue pas et n'a pas joué récemment : vérifié il y a peu
            ids = await self.bot.riot.recent_match_ids(puuid, RECENT_MATCH_COUNT)
            self.activity.ids_checked[puuid] = self.now
            return ids

        return await self._get(("ids", puuid), fetch)

    async def refresh_match_ids(self, puuid: str) -> None:
        """Relit l'historique d'un joueur vu dans la partie d'un autre (une fois par cycle au plus)."""

        async def fetch() -> list[str]:
            # Guetté aux cycles suivants si Riot n'a pas encore publié la partie dans son historique.
            self.activity.last_in_game[puuid] = self.now
            ids = await self.bot.riot.recent_match_ids(puuid, RECENT_MATCH_COUNT)
            self.activity.ids_checked[puuid] = self.now
            return ids

        await self._get(("fresh_ids", puuid), fetch)
        self._results[("ids", puuid)] = self._results[("fresh_ids", puuid)]

    async def match(self, match_id: str) -> Match:
        return await self._get(("match", match_id), lambda: self.bot.riot.get_match(match_id))

    async def ranks(self, puuid: str) -> dict[int, Rank]:
        """Rangs Solo/Duo et Flex (une seule requête League-V4 pour les deux)."""

        async def fetch() -> dict[int, Rank]:
            return ranks_from_entries(await self.bot.riot.league_entries(puuid))

        return await self._get(("rank", puuid), fetch)

    async def rank(self, puuid: str, queue_id: int) -> Rank | None:
        return (await self.ranks(puuid)).get(queue_id)

    async def solo_rank(self, puuid: str) -> Rank | None:
        return await self.rank(puuid, QUEUE_RANKED_SOLO)

    async def active_game(self, puuid: str) -> LiveGame | None:
        return await self._get(("live", puuid), lambda: self.bot.riot.active_game(puuid))

    def known_games(self) -> dict[str, LiveGame | None]:
        """Parties en cours déjà demandées pendant ce cycle, par PUUID, sans les joueurs en erreur."""
        return {
            puuid: future.result()
            for (kind, puuid), future in self._results.items()
            if kind == "live" and future.done() and not future.cancelled() and future.exception() is None
        }

    async def prefetch(self, puuids: set[str]) -> None:
        await asyncio.gather(
            *(self.match_ids(p) for p in puuids),
            *(self.active_game(p) for p in puuids),
            return_exceptions=True,
        )


def _missing_companions(
    matches: list[Match],
    players: list[TrackedPlayer],
    new_matches: dict[str, list[TrackedPlayer]],
    refreshed: set[str],
) -> list[TrackedPlayer]:
    """Joueurs suivis présents dans ces parties, mais dont le bot n'a pas encore vu la partie.

    Spectator ne signale pas toujours un joueur en partie : son historique n'est alors relu que toutes
    les IDLE_RECHECK_SECONDS, bien après celui des joueurs avec qui il vient de jouer.
    """
    return [
        player
        for player in players
        if player.puuid not in refreshed
        and player.last_match_id is not None  # sinon : premier passage, jamais d'alerte
        and any(
            match.participant(player.puuid) is not None
            and player not in new_matches[match.match_id]
            and match_sort_key(match.match_id) > match_sort_key(player.last_match_id)
            for match in matches
        )
    ]


def _ranked_matches(
    matches: list[Match], new_matches: dict[str, list[TrackedPlayer]]
) -> tuple[dict[tuple[str, int], str], Counter[tuple[str, int]]]:
    """Dernière classée de chaque joueur, et nombre de classées, par (PUUID, file).

    Les LP de Riot sont ceux d'après la dernière classée de chaque file (Solo/Duo, Flex) : on ne les
    affiche que sur celle-là.
    """
    last: dict[tuple[str, int], str] = {}
    counts: Counter[tuple[str, int]] = Counter()
    for match in matches:
        for player in new_matches[match.match_id]:
            participant = match.participant(player.puuid)
            if match.is_ranked and participant and not match.is_remake(participant):
                last[(player.puuid, match.queue_id)] = match.match_id
                counts[(player.puuid, match.queue_id)] += 1
    return last, counts


def _game_id(match: Match) -> int | None:
    """« EUW1_123 » → 123, le numéro donné par Spectator-V5."""
    number = match.match_id.rpartition("_")[2]
    return int(number) if number.isdigit() else None


async def _send(channel: Any, what: str, **message: Any) -> discord.Message | None:
    """Envoie un message sous le nom du bot. Refusé par Discord : None, et l'erreur est journalisée
    (« Impossible d'envoyer … »)."""
    try:
        return await channel.send(**message)
    except discord.HTTPException as exc:
        logger.error("Impossible d'envoyer %s : %s", what, exc)
        return None


class TrackingCog(commands.Cog):
    def __init__(self, bot: BotDiff) -> None:
        self.bot = bot
        self.activity = PlayerActivity()

    async def _send_as(
        self, sender: Sender | None, channel: Any, what: str, **message: Any
    ) -> discord.Message | None:
        """Envoie une alerte au nom du joueur, ou sous celui du bot si c'est impossible."""
        if sender is None:
            return await _send(channel, what, **message)
        try:
            sent = await self.bot.senders.send(sender, what, **message)
        except discord.DiscordServerError as exc:  # peut-être envoyé quand même : pas de doublon
            logger.error("Impossible d'envoyer %s : %s", what, exc)
            return None
        return sent or await _send(channel, what, **message)

    async def cog_load(self) -> None:
        self.check_matches.start()
        self.weekly_recap.start()
        self.goal_reminder.start()
        self.daily_lp.start()
        self.season_ranks.start()

    async def cog_unload(self) -> None:
        self.check_matches.cancel()
        self.weekly_recap.cancel()
        self.goal_reminder.cancel()
        self.daily_lp.cancel()
        self.season_ranks.cancel()

    # ── Boucle ──────────────────────────────────────────────
    @tasks.loop(minutes=CHECK_INTERVAL_MINUTES)
    async def check_matches(self) -> None:
        await self.run_cycle()

    @check_matches.before_loop
    async def _before(self) -> None:
        await self.bot.wait_until_ready()

    @check_matches.error
    async def _on_loop_error(self, exc: BaseException) -> None:
        logger.exception("La boucle de suivi a planté, redémarrage.", exc_info=exc)
        await asyncio.sleep(RESTART_DELAY_SECONDS)
        self.check_matches.restart()

    @tasks.loop(time=WEEKLY_RECAP_TIME)
    async def weekly_recap(self) -> None:
        if datetime.now(TIMEZONE).weekday() == 0:  # lundi
            await self.post_weekly_recap()

    @weekly_recap.before_loop
    async def _before_recap(self) -> None:
        await self.bot.wait_until_ready()

    async def post_weekly_recap(self, now: datetime | None = None) -> None:
        """Poste le classement de la semaine précédente sur chaque serveur où quelqu'un a joué."""
        week = Week.containing(now or datetime.now(TIMEZONE), weeks_ago=1)
        for guild_id, channel_id in self.bot.db.guilds_with_channel():
            results = self.bot.db.results_between(guild_id, week.start, week.end)
            channel = self.bot.get_channel(channel_id)
            if not results or channel is None:
                continue
            lang = self.bot.db.get_language(guild_id)
            games = self.bot.db.games_between(guild_id, week.start, week.end)
            embeds, files = await build_week_cards(
                results, games, week, t(lang, "leaderboard_last"), lang, animated=True
            )
            if await _send(channel, f"le classement (serveur {guild_id})", **card_message(embeds, files)):
                log_event("weekly_recap", guild_id=guild_id, players=len(results))

    @tasks.loop(time=GOAL_REMINDER_TIME)
    async def goal_reminder(self) -> None:
        await self.post_goal_reminders()

    @goal_reminder.before_loop
    async def _before_goal_reminder(self) -> None:
        await self.bot.wait_until_ready()

    async def post_goal_reminders(self, now: datetime | None = None) -> None:
        """Point quotidien : où en est chaque objectif en cours (sans notifier personne)."""
        now = now or datetime.now(TIMEZONE)
        today = now.astimezone(TIMEZONE).date()
        db = self.bot.db
        for guild_id, channel_id in db.guilds_with_channel():
            channel = self.bot.get_channel(channel_id)
            players = {p.puuid: p for p in db.list_players(guild_id)}
            goals = [Goal.from_row(row) for row in db.list_goals(guild_id)]
            goals = [g for g in goals if g.status == GoalStatus.ACTIVE]
            if channel is None or not goals:
                continue

            entries, updates = [], {}
            for goal in goals:
                player = players[goal.puuid]
                progress = evaluate(goal, player_rank(player), now)
                if (
                    goal.deadline is not None
                    and goal.deadline < today
                    and progress.state is not State.REACHED
                ):
                    # Date limite dépassée : annoncé une dernière fois, puis l'objectif est clos.
                    goal = replace(goal, status=GoalStatus.FAILED)
                    progress = evaluate(goal, player_rank(player), now)
                    updates[goal.puuid] = {"status": GoalStatus.FAILED}
                elif progress.current_lp is not None:
                    updates[goal.puuid] = {"last_lp": progress.current_lp}
                entries.append((player, progress))

            lang = db.get_language(guild_id)
            embed, files = await build_goals_card(
                entries, t(lang, "goal_reminder_title"), lang, daily=True, picker=self.bot.variants
            )
            if not await _send(
                channel, f"le point objectifs (serveur {guild_id})", **card_message([embed], files)
            ):
                continue
            log_event("goal_reminder", guild_id=guild_id, players=len(entries))
            for puuid, fields in updates.items():
                db.update_goal(puuid, guild_id, **fields)

    @tasks.loop(time=DAILY_LP_TIME)
    async def daily_lp(self) -> None:
        await self.post_daily_lp()

    @daily_lp.before_loop
    async def _before_daily_lp(self) -> None:
        await self.bot.wait_until_ready()

    async def post_daily_lp(self, now: datetime | None = None) -> None:
        """Poste les LP de la veille sur chaque serveur où quelqu'un a joué en Solo/Duo."""
        yesterday = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE).date() - timedelta(days=1)
        db = self.bot.db
        for guild_id, channel_id in db.guilds_with_channel():
            channel = self.bot.get_channel(channel_id)
            if channel is None or not db.get_option(guild_id, "daily_lp"):
                continue
            days = compute_day(db.games_between(guild_id, *day_bounds(yesterday)))
            if not days:
                continue
            embed, files = await build_daily_lp_card(
                days, yesterday, guild_id, self.bot.variants, db.get_language(guild_id)
            )
            if await _send(channel, f"le bilan LP (serveur {guild_id})", **card_message([embed], files)):
                log_event("daily_lp", guild_id=guild_id, players=len(days))

    @tasks.loop(hours=SEASON_SAVE_HOURS)
    async def season_ranks(self) -> None:
        if datetime.now(TIMEZONE) >= SEASON_SAVE_UNTIL:
            self.season_ranks.stop()
            return
        await self.save_season_ranks()

    @season_ranks.before_loop
    async def _before_season_ranks(self) -> None:
        await self.bot.wait_until_ready()

    async def save_season_ranks(self) -> None:
        """Relève le rang Solo/Duo et Flex de chaque compte suivi, tant que la saison n'est pas finie."""
        db, saved = self.bot.db, 0
        stale = db.stale_puuids()
        for puuid in dict.fromkeys(p.puuid for p in db.get_all_players() if p.puuid not in stale):
            try:
                ranks = ranks_from_entries(await self.bot.riot.league_entries(puuid))
                for queue_id, rank in ranks.items():
                    _save_season_rank(db, puuid, queue_id, rank)
                saved += 1
            except RiotAPIError as exc:
                logger.warning("Rang de fin de saison non relevé pour %s : %s", puuid, exc)
            except Exception:
                logger.exception("Erreur inattendue (rang de fin de saison) pour %s", puuid)
            await asyncio.sleep(SEASON_SAVE_PAUSE_S)
        logger.info("Rangs de la saison %s relevés pour %d compte(s).", SEASON, saved)

    async def run_cycle(self, now: float | None = None) -> None:
        # PUUID d'une ancienne clé Riot, pas encore remplacé : Riot le refuserait à chaque requête.
        stale = self.bot.db.stale_puuids()
        players = [p for p in self.bot.db.get_all_players() if p.puuid not in stale]
        by_guild: dict[int, list[TrackedPlayer]] = defaultdict(list)
        for player in players:
            by_guild[player.guild_id].append(player)

        cache = CycleCache(self.bot, now, self.activity)
        channels = {gid: self._alert_channel(gid) for gid in by_guild}
        active = {p.puuid for p in players if channels[p.guild_id] is not None}
        await cache.prefetch(active)

        for guild_id, guild_players in by_guild.items():
            channel = channels[guild_id]
            if channel is None:
                continue
            try:
                await self._process_guild(guild_id, guild_players, channel, cache)
            except Exception:
                logger.exception("Erreur inattendue pour le serveur %s", guild_id)
            try:
                await self._post_live_alerts(guild_id, guild_players, channel, cache)
            except Exception:
                logger.exception("Erreur inattendue (alerte en game) pour le serveur %s", guild_id)
            try:
                await self._post_session_recaps(guild_id, guild_players, channel, now or time.time())
            except Exception:
                logger.exception("Erreur inattendue (récap de session) pour le serveur %s", guild_id)

        try:
            await self._refresh_riot_ids(players, cache.now)
        except Exception:
            logger.exception("Erreur inattendue (mise à jour des Riot ID)")

        await self.bot.panels.update_all(cache.known_games(), cache.now)

        if cache.live_outages:
            logger.warning(
                "Spectator indisponible côté Riot (statut %s) : partie en cours inconnue pour %d joueur(s).",
                ", ".join(str(s) for s in sorted(set(cache.live_outages.values()))),
                len(cache.live_outages),
            )

    def _alert_channel(self, guild_id: int) -> Any:
        channel_id = self.bot.db.get_channel(guild_id)
        return self.bot.get_channel(channel_id) if channel_id is not None else None

    async def _process_guild(
        self, guild_id: int, players: list[TrackedPlayer], channel: Any, cache: CycleCache
    ) -> None:
        lang = self.bot.db.get_language(guild_id)
        new_matches, matches = await self._detect_matches(players, cache)
        for match in matches:
            for player in new_matches[match.match_id]:
                participant = match.participant(player.puuid)
                if participant and participant.tag:
                    self._rename(players, player.puuid, participant.name, participant.tag, cache.now)
        played_ranked = await self._send_match_alerts(matches, new_matches, channel, cache, lang)
        await self._check_ranks_and_goals(played_ranked, channel, cache, lang)

    async def _detect_matches(
        self, players: list[TrackedPlayer], cache: CycleCache
    ) -> tuple[dict[str, list[TrackedPlayer]], list[Match]]:
        """Joueurs suivis de chaque nouvelle partie (par ID), et ces parties de la plus ancienne à la plus récente."""
        new_matches: dict[str, list[TrackedPlayer]] = defaultdict(list)
        await self._collect_new_matches(players, cache, new_matches)
        matches = await self._fetch_matches(new_matches, cache)

        # Joueurs suivis de ces mêmes parties pas encore détectés : leur historique est relu tout de suite,
        # pour une seule alerte par partie.
        fetched = set(new_matches)
        refreshed: set[str] = set()
        pending = matches
        while companions := _missing_companions(pending, players, new_matches, refreshed):
            refreshed.update(p.puuid for p in companions)
            await asyncio.gather(
                *(cache.refresh_match_ids(p.puuid) for p in companions), return_exceptions=True
            )
            await self._collect_new_matches(companions, cache, new_matches)
            # Ces joueurs ont pu finir d'autres parties, avec d'autres joueurs suivis.
            pending = await self._fetch_matches(set(new_matches) - fetched, cache)
            fetched = set(new_matches)
            matches += pending
        matches.sort(key=lambda m: match_sort_key(m.match_id))
        return new_matches, matches

    async def _collect_new_matches(
        self, players: list[TrackedPlayer], cache: CycleCache, new_matches: dict[str, list[TrackedPlayer]]
    ) -> None:
        """Ajoute à `new_matches` les parties de ces joueurs ; un joueur en erreur n'arrête pas les autres."""
        for player in players:
            try:
                for match_id in await self._new_match_ids(player, cache):
                    new_matches[match_id].append(player)
            except RiotAPIError as exc:
                logger.error("Erreur API pour %s : %s", player.ref.display, exc)
            except Exception:
                logger.exception("Erreur inattendue pour %s", player.ref.display)

    async def _send_match_alerts(
        self,
        matches: list[Match],
        new_matches: dict[str, list[TrackedPlayer]],
        channel: Any,
        cache: CycleCache,
        lang: str,
    ) -> RankedPlayers:
        """Une alerte par match. Renvoie les joueurs qui ont joué une classée."""
        last_ranked, ranked_counts = _ranked_matches(matches, new_matches)
        # Rangs nécessaires aux LP, demandés en même temps (gardés par le cache du cycle, erreurs comprises).
        puuids = {puuid for puuid, _ in last_ranked}
        await asyncio.gather(*(cache.ranks(puuid) for puuid in puuids), return_exceptions=True)

        played_ranked: RankedPlayers = {}
        for match in matches:
            players = new_matches[match.match_id]
            lp: dict[str, LpChange] = {}
            lp_deltas: dict[str, int | None] = {}
            for player in players:
                ranked = player.puuid, match.queue_id
                if last_ranked.get(ranked) == match.match_id:
                    change = await self._lp_change(player, cache, match.queue_id, ranked_counts[ranked])
                    if change is not None:
                        lp[player.puuid] = change
                    # Les LP gardés (récap de session, classement de la semaine) sont ceux du Solo/Duo.
                    if match.is_ranked_solo:
                        lp_deltas[player.puuid] = change.delta if change else None
            try:
                await self._send_match_alert(match, players, channel, lp, lp_deltas, lang)
            except Exception:
                logger.exception("Erreur inattendue pour le match %s", match.match_id)
                continue
            if match.is_ranked:
                for p in players:
                    part = match.participant(p.puuid)
                    ranked = p.puuid, match.queue_id
                    played_ranked[ranked] = RankedGames(
                        p, part.champion if part else None, max(ranked_counts[ranked], 1)
                    )
        return played_ranked

    async def _check_ranks_and_goals(
        self, played_ranked: RankedPlayers, channel: Any, cache: CycleCache, lang: str
    ) -> None:
        """Un rang ne peut changer qu'après une partie classée dans sa file (Solo/Duo ou Flex)."""
        for (_, queue_id), ranked in played_ranked.items():
            player, champion, new_season = ranked.player, ranked.champion, False
            try:
                new_season = await self._check_rank(
                    player, channel, cache, lang, queue_id, champion, ranked.count
                )
            except RiotAPIError as exc:
                logger.error("Erreur récupération rang pour %s : %s", player.ref.display, exc)
            except Exception:
                logger.exception("Erreur inattendue (rang) pour %s", player.ref.display)
            if queue_id != QUEUE_RANKED_SOLO:
                continue  # les objectifs portent sur le rang Solo/Duo
            try:
                await self._check_goal(player, channel, lang, champion, new_season)
            except Exception:
                logger.exception("Erreur inattendue (objectif) pour %s", player.ref.display)

    async def _fetch_matches(self, match_ids: Iterable[str], cache: CycleCache) -> list[Match]:
        """Détail des matchs, demandés en même temps ; ceux en erreur sont journalisés et ignorés."""
        ids = sorted(match_ids, key=match_sort_key)
        results = await asyncio.gather(*(cache.match(mid) for mid in ids), return_exceptions=True)
        matches: list[Match] = []
        for match_id, result in zip(ids, results, strict=True):
            if isinstance(result, RiotAPIError):
                logger.error("Impossible de récupérer le match %s : %s", match_id, result)
            elif isinstance(result, BaseException):
                logger.error("Erreur inattendue pour le match %s", match_id, exc_info=result)
            else:
                matches.append(result)
        return matches

    async def _refresh_riot_ids(self, players: list[TrackedPlayer], now: float) -> None:
        """Relit le Riot ID des comptes pas vérifiés depuis un jour (quelques-uns par cycle)."""
        puuids = dict.fromkeys(p.puuid for p in players)
        due = [puuid for puuid in puuids if self.activity.riot_id_due(puuid, now)]
        for puuid in due[:RIOT_ID_REFRESH_PER_CYCLE]:
            self.activity.riot_id_checked[puuid] = now
            try:
                account = await self.bot.riot.get_account_by_puuid(puuid)
            except RiotAPIError as exc:
                logger.warning("Riot ID introuvable pour le PUUID %s : %s", puuid, exc)
                continue
            name, tag = account.get("gameName"), account.get("tagLine")
            if name and tag:
                self._rename(players, puuid, name, tag, now)

    def _rename(self, players: list[TrackedPlayer], puuid: str, name: str, tag: str, now: float) -> None:
        """Enregistre le Riot ID actuel d'un compte s'il a changé (base et joueurs du cycle)."""
        self.activity.riot_id_checked[puuid] = now
        old = ""
        for player in players:
            if player.puuid == puuid and (player.riot_id, player.tag) != (name, tag):
                old = player.ref.display
                player.riot_id, player.tag = name, tag
        # Déjà enregistré par un autre serveur pendant ce cycle : seuls ses joueurs en mémoire changent.
        if self.bot.db.rename_player(puuid, name, tag):
            logger.info("Riot ID changé : %s → %s#%s", old or puuid, name, tag)
            log_event("riot_id_changed", old=old, new=f"{name}#{tag}")

    async def _new_match_ids(self, player: TrackedPlayer, cache: CycleCache) -> list[str]:
        """Matchs plus récents que le dernier traité. Met à jour le dernier match en base."""
        match_ids = await cache.match_ids(player.puuid)
        if not match_ids:
            return []

        db = self.bot.db
        if player.last_match_id is None:
            # Premier passage : on enregistre l'état actuel sans alerter.
            db.update_last_match_id(player.puuid, player.guild_id, match_ids[0])
            try:
                ranks = await cache.ranks(player.puuid)
            except RiotAPIError:
                ranks = {}
            for queue_id, rank in ranks.items():
                _save_rank(db, player, queue_id, rank)
                _save_season_rank(db, player.puuid, queue_id, rank)
            return []

        new = list(takewhile(lambda mid: mid != player.last_match_id, match_ids))
        if new:
            self.activity.game_found(player.puuid)
            db.update_last_match_id(player.puuid, player.guild_id, match_ids[0])
            player.last_match_id = match_ids[0]
        return new

    async def _lp_change(
        self, player: TrackedPlayer, cache: CycleCache, queue_id: int, games: int
    ) -> LpChange | None:
        """Rang actuel et variation de LP depuis le rang enregistré (None si inconnu). Pas de variation si les
        rangs ont été remis à zéro entre-temps. `games` : classées jouées depuis ce rang."""
        try:
            new = await cache.rank(player.puuid, queue_id)
        except RiotAPIError as exc:
            logger.error("Erreur récupération LP pour %s : %s", player.ref.display, exc)
            return None
        if new is None:
            return None
        old = _stored_rank(player, queue_id)
        return LpChange(None if season_reset(old, new, games) else old, new)

    async def _send_match_alert(
        self,
        match: Match,
        players: list[TrackedPlayer],
        channel: Any,
        lp: dict[str, LpChange] | None = None,
        lp_deltas: dict[str, int | None] | None = None,
        lang: str = DEFAULT_LANGUAGE,
    ) -> None:
        lp_deltas = lp_deltas or {}
        guild_id = players[0].guild_id
        if match.ended_at is not None:
            for player in players:
                self.activity.last_game[player.puuid] = match.match_id, match.ended_at
        # Pas d'alerte pour un remake : il ne compte nulle part.
        players = [
            p
            for p in players
            if (part := match.participant(p.puuid)) is not None and not match.is_remake(part)
        ]
        game_id = _game_id(match)
        if not players:
            if game_id is not None:
                self.bot.db.settle_predictions(guild_id, game_id, None, None)
            return
        # ARAM, Arène et modes spéciaux : alerte seule, sans toucher aux stats ni aux séries.
        counted = counts_for_leaderboard(match)
        if counted:
            for player in players:
                self._record_result(match, player, lp_deltas.get(player.puuid))
        streaks = {p.puuid: p.streak for p in players} if counted else {}

        refs = [p.ref for p in players]
        embeds, files, view = await build_match_embed(
            match,
            refs,
            streaks=streaks,
            lp=lp,
            lang=lang,
        )
        sender = await self.bot.senders.get(channel, refs)
        intro = alert_text(match, refs, self.bot.variants, guild_id, lang, sender is not None, streaks, lp)
        if game_id is not None:
            winner = winning_team(match)
            votes = self.bot.db.settle_predictions(guild_id, game_id, winner, match.ended_at)
            if votes and winner is not None:
                teams = {part.team_id for p in players if (part := match.participant(p.puuid)) is not None}
                result = prediction_result_text(votes, winner, teams, self.bot.variants, guild_id, lang)
                intro = f"{intro}\n{result}"
        what = f"l'alerte du match {match.match_id}"
        message = card_message(embeds, files, view, intro)
        # Un webhook ne peut pas répondre à un message.
        if sender is None and (reference := self._live_alert_reference(match, guild_id, channel)) is not None:
            message["reference"] = reference
        if not await self._send_as(sender, channel, what, **message):
            return
        logger.info("Alerte envoyée pour le match %s (serveur %s).", match.match_id, players[0].guild_id)
        log_event(
            "match_alert",
            match_id=match.match_id,
            guild_id=players[0].guild_id,
            players=[p.ref.display for p in players],
        )

    def _live_alert_reference(
        self, match: Match, guild_id: int, channel: Any
    ) -> discord.MessageReference | None:
        """L'alerte de début de cette partie, pour y répondre. Supprimée entre-temps : Discord l'ignore."""
        game_id = _game_id(match)
        message_id = self.bot.db.live_alert(guild_id, game_id, channel.id) if game_id is not None else None
        if message_id is None:
            return None
        return discord.MessageReference(
            message_id=message_id, channel_id=channel.id, guild_id=guild_id, fail_if_not_exists=False
        )

    def _record_result(self, match: Match, player: TrackedPlayer, lp_change: int | None) -> None:
        """Enregistre la partie et la série du joueur."""
        participant = match.participant(player.puuid)
        assert participant is not None
        self.bot.db.record_match_result(
            player.puuid,
            player.guild_id,
            match.match_id,
            participant.win,
            match.ended_at or int(time.time()),
            stats=GameStats(
                kills=participant.kills,
                deaths=participant.deaths,
                assists=participant.assists,
                vision=participant.vision,
                champion=participant.champion,
                team_id=participant.team_id,
            ),
            lp_delta=lp_change,
            duration=match.duration,
            queue_id=match.queue_id,
        )
        if participant.win:
            player.streak = max(player.streak, 0) + 1
        else:
            player.streak = min(player.streak, 0) - 1
        self.bot.db.update_streak(player.puuid, player.guild_id, player.streak)

    def _moments(self, player: TrackedPlayer, game: LiveGame, now: float) -> list[str]:
        """Ce qu'on sait du joueur quand il lance `game` : première partie, relance, série en cours
        (i18n.VARIANT_MOMENTS). Vide dans le doute. `player.live_game_id` : encore la partie d'avant."""
        counted = self.bot.db.last_game(player.puuid, player.guild_id)
        last = self.activity.last_game.get(player.puuid) or counted
        # Des parties inconnues depuis (bot arrêté, partie pas encore publiée par Riot) : on ne dit rien.
        if last is None or last[0] != player.last_match_id:
            return []
        if player.live_game_id is not None and player.live_game_id > match_sort_key(last[0]):
            return []
        pause = (game.started_at or now) - last[1]
        if pause >= FIRST_GAME_GAP:
            return ["first"]
        if pause > SESSION_GAP:
            return []
        # La série ne compte ni l'ARAM ni l'Arène : on n'en parle que juste après une partie qui compte.
        if counted is None or counted[0] != last[0]:
            return ["again"]
        if player.streak <= LOSING_STREAK:
            return ["again", "losing"]
        return ["again", "winning"] if player.streak >= WINNING_STREAK else ["again"]

    async def _post_live_alerts(
        self, guild_id: int, players: list[TrackedPlayer], channel: Any, cache: CycleCache
    ) -> None:
        """Une alerte par partie qui vient de commencer (les joueurs suivis d'une même partie ensemble)."""
        games: dict[int, LiveGame] = {}
        moments: dict[str, list[str]] = {}
        new_players: dict[int, list[TrackedPlayer]] = defaultdict(list)
        for player in players:
            try:
                game = await cache.active_game(player.puuid)
            except RiotAPIError as exc:
                if exc.status == 0 or exc.status >= 500:
                    cache.live_outages[player.puuid] = exc.status
                else:
                    logger.error("Erreur API (partie en cours) pour %s : %s", player.ref.display, exc)
                continue
            if game is None or game.game_id == player.live_game_id:
                continue
            moments[player.puuid] = self._moments(player, game, cache.now)
            # Retenue même sans alerte (partie personnalisée…) : on ne la redemande pas à Riot pour rien.
            self.bot.db.update_live_game(player.puuid, guild_id, game.game_id)
            player.live_game_id = game.game_id
            if game.worth_an_alert:
                games[game.game_id] = game
                new_players[game.game_id].append(player)

        if not self.bot.db.get_option(guild_id, "live_alerts"):
            # Les parties restent repérées et retenues : elles servent au suivi (historique à relire), et
            # réactiver l'alerte n'annonce pas celles déjà en cours.
            return

        lang = self.bot.db.get_language(guild_id)
        for game_id, game in games.items():
            game_players = new_players[game_id]
            refs = [p.ref for p in game_players]
            sender = await self.bot.senders.get(channel, refs)
            names = ", ".join(ref.cited(signed=sender is not None) for ref in refs)
            first, *others = (moments[p.puuid] for p in game_players)
            key = live_key(game, game_players, [m for m in first if all(m in other for other in others)])
            intro = self.bot.variants.pick(guild_id, lang, key, names=names)
            embed, files = await build_live_card(game, game_players, lang)
            view = None
            if self.bot.db.get_option(guild_id, "predictions"):
                view = prediction_view(
                    game_id, predictable_teams(game, [p.puuid for p in game_players]), lang
                )
            message = card_message([embed], files, view, intro)
            what = f"l'alerte en game (partie {game_id})"
            if sent := await self._send_as(sender, channel, what, **message):
                self.bot.db.save_live_alert(guild_id, game_id, channel.id, sent.id)
                log_event(
                    "live_alert",
                    game_id=game_id,
                    guild_id=guild_id,
                    players=[p.ref.display for p in game_players],
                )

    async def _post_session_recaps(
        self, guild_id: int, players: list[TrackedPlayer], channel: Any, now: float
    ) -> None:
        """Récap de chaque session terminée (1 h sans partie) d'au moins 3 parties."""
        db = self.bot.db
        lang = db.get_language(guild_id)
        for player in players:
            mark = db.session_recap_at(player.puuid, guild_id)
            if mark is None:
                # Premier passage : les parties déjà enregistrées n'ont pas de récap.
                db.set_session_recap_at(player.puuid, guild_id, db.last_game_end(player.puuid, guild_id) or 0)
                continue
            sessions = finished_sessions(db.games_after(player.puuid, guild_id, mark), now)
            for session in sessions:
                if not worth_a_recap(session, now):
                    continue
                sender = await self.bot.senders.get(channel, [player.ref])
                embed, files = await build_session_card(
                    player, session, lang, self.bot.variants, signed=sender is not None
                )
                what = f"le récap de session de {player.ref.display}"
                if await self._send_as(sender, channel, what, **card_message([embed], files)):
                    log_event(
                        "session_recap", guild_id=guild_id, player=player.ref.display, games=session.count
                    )
            if sessions:
                db.set_session_recap_at(player.puuid, guild_id, sessions[-1].ended_at)

    async def _check_rank(
        self,
        player: TrackedPlayer,
        channel: Any,
        cache: CycleCache,
        lang: str = DEFAULT_LANGUAGE,
        queue_id: int = QUEUE_RANKED_SOLO,
        champion: str | None = None,
        games: int = 1,
    ) -> bool:
        """Annonce la montée ou la descente et enregistre le rang. True si les rangs ont été remis à zéro
        (nouvelle saison) : ce n'est pas une descente, rien n'est annoncé."""
        new = await cache.rank(player.puuid, queue_id)
        if new is None:
            return False
        old = _stored_rank(player, queue_id)
        if old is not None and season_reset(old, new, games):
            # Normalement déjà enregistré, sauf si le bot était arrêté à la fin de la saison.
            missing = self.bot.db.season_rank(SEASON, player.puuid, queue_id) is None
            if missing and datetime.now(TIMEZONE) < SEASON_FORGOTTEN:
                self.bot.db.save_season_rank(SEASON, player.puuid, queue_id, old)
            _save_rank(self.bot.db, player, queue_id, new, games)
            log_event(
                "season_reset",
                guild_id=player.guild_id,
                player=player.ref.display,
                queue_id=queue_id,
                old=f"{old.tier} {old.division}",
                new=f"{new.tier} {new.division}",
            )
            return True

        change = detect_rank_change(player.ref, old, new, queue_id)
        # Le rang visé : l'alerte d'objectif, juste après, dit la même chose en mieux.
        if change is not None and not self._reaches_goal(player, change, lang):
            index = self.bot.variants.index(player.guild_id, lang, change.key)
            await self._send_rank_change(change, channel, lang, index, champion)

        if old != new:
            _save_rank(self.bot.db, player, queue_id, new, games)
        _save_season_rank(self.bot.db, player.puuid, queue_id, new)
        return False

    def _reaches_goal(self, player: TrackedPlayer, change: RankChange, lang: str) -> bool:
        """La montée mène exactement au rang de l'objectif en cours (au-delà, les deux alertes sont utiles)."""
        if not change.promoted or change.queue_id != QUEUE_RANKED_SOLO:
            return False
        row = self.bot.db.get_goal(player.puuid, player.guild_id)
        if row is None:
            return False
        goal = Goal.from_row(row)
        target = Rank(goal.target_tier, goal.target_division)
        return goal.status == GoalStatus.ACTIVE and short_label(target, lang) == short_label(change.new, lang)

    async def _check_goal(
        self,
        player: TrackedPlayer,
        channel: Any,
        lang: str = DEFAULT_LANGUAGE,
        champion: str | None = None,
        new_season: bool = False,
    ) -> None:
        """Après une classée : objectif atteint ou tout proche → alerte (avec mention du membre lié).

        `new_season` : les rangs viennent d'être remis à zéro, la progression repart du nouveau rang."""
        db = self.bot.db
        row = db.get_goal(player.puuid, player.guild_id)
        if row is None:
            return
        goal = Goal.from_row(row)
        if goal.status != GoalStatus.ACTIVE:
            return
        now = int(time.time())
        current = player_rank(player)
        updates: dict[str, object] = {"last_played_at": now}
        if (goal.start_lp is None or new_season) and current is not None:
            # Objectif fixé sans être classé, ou nouvelle saison : le départ est la première classée.
            updates["start_lp"] = total_lp(current)
            goal = replace(goal, start_lp=total_lp(current))
        if new_season:
            updates.update(last_lp=total_lp(current), close_alert_sent=0)
            goal = replace(goal, close_alert_sent=False)

        progress = evaluate(goal, current, datetime.now(TIMEZONE))
        key = None
        if progress.state is State.REACHED:
            updates.update(status=GoalStatus.ACHIEVED, achieved_at=now)
            key = "goal_reached_alert"
        elif progress.state is State.CLOSE and not goal.close_alert_sent:
            updates["close_alert_sent"] = 1
            key = "goal_close_alert"
        db.update_goal(player.puuid, player.guild_id, **updates)
        if key is None:
            return
        sender = await self.bot.senders.get(channel, [player.ref])
        signed = sender is not None
        message = self.bot.variants.pick(
            player.guild_id,
            lang,
            key,
            # Envoyé au nom du joueur : son @ remplace le pseudo, au lieu de s'y ajouter.
            who=f"<@{player.discord_id}>" if player.discord_id and not signed else "",
            player=player.ref.label(signed) if signed else player.ref.display,
            target=target_label(goal.target_tier, goal.target_division, lang),
            remaining=progress.remaining_lp,
        )
        text = message.replace("  ", " ")
        cards: Cards = ([], [])
        if progress.state is State.REACHED:
            target = Rank(goal.target_tier, goal.target_division)
            cards = await build_goal_reached_card(text, target, lang, champion)
        alert = _animated_message(cards, text)
        alert["allowed_mentions"] = discord.AllowedMentions(users=True)
        await self._send_as(sender, channel, "l'alerte d'objectif", **alert)

    async def _send_rank_change(
        self,
        change: RankChange,
        channel: Any,
        lang: str = DEFAULT_LANGUAGE,
        index: int = 0,
        champion: str | None = None,
    ) -> None:
        sender = await self.bot.senders.get(channel, [change.player])
        what, text = "le changement de rang", change.message(lang, index, signed=sender is not None)
        if not change.tier_changed:
            no_ping = discord.AllowedMentions.none()
            await self._send_as(sender, channel, what, content=text, allowed_mentions=no_ping)
            return
        cards = await build_rank_change_card(text, change.old, change.new, change.promoted, lang, champion)
        await self._send_as(sender, channel, what, **_animated_message(cards, text))


def _animated_message(cards: Cards, text: str) -> dict[str, Any]:
    """Phrase et animation ; la phrase seule si l'animation n'a pas pu être dessinée."""
    embeds, files = cards
    return card_message(embeds, files, content=None if embeds else text)


def _stored_rank(player: TrackedPlayer, queue_id: int = QUEUE_RANKED_SOLO) -> Rank | None:
    """Rang enregistré en base pour cette file (Solo/Duo ou Flex)."""
    if queue_id == QUEUE_RANKED_FLEX:
        tier, division, lp = player.flex_tier, player.flex_rank, player.flex_lp
    else:
        tier, division, lp = player.solo_tier, player.solo_rank, player.solo_lp
    if not (tier and division):
        return None
    return Rank(tier, division, lp)


def _save_season_rank(db: Database, puuid: str, queue_id: int, rank: Rank) -> None:
    """Met à jour le rang final de la saison, sauf avec un rang déjà remis à zéro."""
    saved, now = db.season_rank(SEASON, puuid, queue_id), datetime.now(TIMEZONE)
    # Jamais classé avant la fin : un rang relevé après est celui de la nouvelle saison.
    if now < SEASON_END if saved is None else now < SEASON_SAVE_UNTIL and not is_newer_season(saved, rank):
        db.save_season_rank(SEASON, puuid, queue_id, rank)


def _save_rank(db: Database, player: TrackedPlayer, queue_id: int, rank: Rank, games: int = 1) -> None:
    """Enregistre le rang d'une file, en base (et dans la courbe de /profile) et sur le joueur du cycle.
    `games` : classées jouées depuis le rang précédent."""
    if queue_id == QUEUE_RANKED_SOLO and rank.total_lp is not None:
        points = db.lp_history(player.puuid, queue_id)
        new_season = bool(points) and season_reset(rank_from_total(points[-1].total), rank, games)
        db.record_lp(player.puuid, queue_id, rank.total_lp, int(time.time()), new_season)
    if queue_id == QUEUE_RANKED_FLEX:
        db.update_flex_rank(player.puuid, player.guild_id, rank.tier, rank.division, rank.lp)
        player.flex_tier, player.flex_rank, player.flex_lp = rank.tier, rank.division, rank.lp
    else:
        db.update_rank(player.puuid, player.guild_id, rank.tier, rank.division, rank.lp)
        player.solo_tier, player.solo_rank, player.solo_lp = rank.tier, rank.division, rank.lp


async def setup(bot: BotDiff) -> None:
    await bot.add_cog(TrackingCog(bot))
