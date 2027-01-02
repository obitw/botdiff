"""Dessin des cartes. Ici, ni base ni Riot : des textes déjà traduits et des images déjà téléchargées."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PIL import Image

from . import draw
from .draw import AMBER, BOLD, LOSS, MARGIN, MUTED, TEXT, TITLE, WHITE, WIDTH, WIN, Color, write

RIGHT = WIDTH - MARGIN
LABEL = 31  # libellés des stats
MAX_HEIGHT = 750  # au-delà, Discord réduit l'image en largeur aussi


@dataclass(frozen=True)
class Stat:
    label: str
    value: str
    color: Color = WHITE


def signed_color(value: float) -> Color:
    return WIN if value > 0 else LOSS if value < 0 else MUTED


def score_color(score: float) -> Color:
    return WIN if score >= 6.5 else AMBER if score >= 4 else LOSS


def _header(img: Image.Image, title: str, subtitle: str = "") -> None:
    """Titre en capitales, et précision à droite sur la même ligne."""
    side = draw.text_width(subtitle, 34) if subtitle else 0
    write(img, (MARGIN, 82), title.upper(), 62, WHITE, TITLE, max_width=RIGHT - MARGIN - side - 30)
    if subtitle:
        write(img, (RIGHT, 80), subtitle, 34, MUTED, align="r")


def _stats(img: Image.Image, stats: list[Stat], top: int, height: int = 112, size: int = 54) -> None:
    """Bandeau de stats : la valeur en grand, le libellé dessous. Colonnes à la largeur de leur contenu."""
    draw.box(img, (MARGIN, top, RIGHT, top + height), draw.INK, 0.55, 18)
    draw.box(img, (MARGIN, top, RIGHT, top + height), draw.PANEL, 0.06, 18)
    pad = 26

    def width(stat: Stat, at: int) -> float:
        return max(draw.text_width(stat.value, at, BOLD), draw.text_width(stat.label.upper(), LABEL))

    room = RIGHT - MARGIN - 2 * pad
    while size > 34 and sum(width(s, size) for s in stats) > room - 24 * (len(stats) - 1):
        size -= 2
    widths = [width(s, size) for s in stats]
    gap = (room - sum(widths)) / max(len(stats) - 1, 1)
    x = MARGIN + pad
    for stat, w in zip(stats, widths, strict=True):
        write(img, (x, top + height * 0.54), stat.value, size, stat.color, BOLD)
        write(img, (x, top + height * 0.86), stat.label.upper(), LABEL, MUTED)
        x += w + gap


def _grid(count: int, top: int, row: int, max_one: int, smallest: int = 56) -> tuple[int, int, int, float]:
    """Mise en page d'une liste : (colonnes, lignes, hauteur de ligne, largeur de colonne)."""
    columns = 1 if count <= max_one else 2
    rows = math.ceil(count / columns)
    height = min(row, max((MAX_HEIGHT - top - 24) // rows, smallest))
    return columns, rows, height, (RIGHT - MARGIN - 28 * (columns - 1)) / columns


# ── Alerte de fin de partie ─────────────────────────────────
MULTI_KILL_COLORS: dict[int, Color] = {2: draw.SILVER, 3: AMBER, 4: (255, 140, 60), 5: (255, 84, 120)}


@dataclass(frozen=True)
class Badge:
    text: str
    color: Color


def place_color(place: int) -> Color:
    """Or, argent, bronze ; rouge pour le dernier d'une partie à dix."""
    return draw.PODIUM[place - 1] if place <= 3 else LOSS if place == 10 else MUTED


@dataclass(frozen=True)
class Opponent:
    """Adversaire au même poste."""

    champion: str
    icon: Image.Image | None
    kda: str
    badges: list[Badge]


def _badges(img: Image.Image, xy: tuple[float, float], badges: list[Badge], size: int, gap: int) -> None:
    x = xy[0]
    for badge in badges:
        x += draw.pill(img, (x, xy[1]), badge.text, badge.color, size) + gap


def _badges_width(badges: list[Badge], size: int, gap: int) -> float:
    return sum(draw.pill_width(b.text, size) + gap for b in badges)


def _opponent(
    img: Image.Image, opponent: Opponent, position: Image.Image | None, top: int, height: int = 72
) -> float:
    """Le poste, puis « VS Zed 8 / 7 / 4 », dans un cadre à la largeur de son contenu. Renvoie son bord droit."""
    text_left, space, size, gap = MARGIN + 206, 24, 30, 9
    name, name_size = draw.fit(opponent.champion, 40, BOLD, 260)
    kda_left = text_left + draw.text_width(name, name_size, BOLD) + space
    badges_left = kda_left + draw.text_width(opponent.kda, 38, BOLD) + space
    # Sans badge, le cadre s'arrête après le KDA.
    right = badges_left + _badges_width(opponent.badges, size, gap) - gap + 16
    area = (MARGIN, top, right, top + height)
    draw.box(img, area, draw.INK, 0.55, 18)
    draw.box(img, area, draw.PANEL, 0.06, 18)
    base = top + 50
    draw.paste_emblem(img, position, (MARGIN + 38, top + height / 2), 42)
    write(img, (MARGIN + 74, base - 1), "VS", 36, MUTED, TITLE)
    draw.paste_icon(img, opponent.icon, (MARGIN + 128, top + 6), 60)
    write(img, (text_left, base), name, name_size, WHITE, BOLD)
    write(img, (kda_left, base), opponent.kda, 38, MUTED, BOLD)
    _badges(img, (badges_left, base - 3), opponent.badges, size, gap)
    return right


@dataclass(frozen=True)
class GamePicture:
    player: str  # vide si la phrase du message le dit déjà
    champion: str
    result: str
    color: Color
    context: str  # file et durée
    stats: list[Stat]
    streak: str | None
    streak_color: Color
    art: Image.Image | None
    spells: list[Image.Image]
    items: list[Image.Image]
    position: Image.Image | None
    emblem: Image.Image | None
    rank: str
    lp: str
    badges: list[Badge] = field(default_factory=list)  # place dans la partie, multikill
    opponent: Opponent | None = None


def draw_game(game: GamePicture) -> Image.Image:
    img = draw.canvas(492 if game.opponent else 420, game.color)
    draw.paste_art(img, game.art)
    # Badges et série dans le coin : à côté du nom, ils cacheraient le visage du champion.
    corner = _badges_width(game.badges, 34, 9) - 9 if game.badges else 0
    _badges(img, (RIGHT - corner, 68), game.badges, 34, 9)
    if game.streak:
        size, base = (28, 122) if game.badges else (32, 68)
        width = draw.pill(img, (RIGHT, base), game.streak, game.streak_color, size, "r")
        corner = corner or width
    room = RIGHT - MARGIN - (corner + 24 if corner else 0)
    x = MARGIN
    if game.player:
        x += write(img, (x, 68), game.player, 42, WHITE, BOLD, max_width=260) + 18
    x += write(img, (x, 68), game.result.upper(), 42, game.color, BOLD) + 18
    room = max(room - (x - MARGIN), 80)
    size = 36 if draw.text_width(game.context, 36) <= room else 32
    write(img, (x, 67), game.context, size, MUTED, max_width=room, stroke=2)
    write(img, (MARGIN - 4, 158), game.champion.upper(), 104, WHITE, TITLE, max_width=780)

    _stats(img, game.stats, 184)

    top, size = 318, 66
    x = MARGIN
    for icons, slots, small in ((game.spells, 2, 52), (game.items, 7, size)):
        for i in range(slots):
            draw.paste_icon(img, icons[i] if i < len(icons) else None, (x, top + (size - small) / 2), small)
            x += small + 7
        x += 14
    free = MARGIN  # bord gauche de la place libre sous le rang
    if game.opponent is not None:
        free = _opponent(img, game.opponent, game.position, 400) + 16
    if game.emblem is not None:
        half = max(draw.text_width(game.rank, 42, BOLD), draw.text_width(game.lp, 35)) / 2
        center = min(RIGHT - 80, RIGHT - half)
        if game.opponent is not None and center - half >= free:
            # Le rang sous l'emblème, à droite de l'adversaire.
            draw.paste_emblem(img, game.emblem, (center, top + size / 2), 96)
            write(img, (center, 434), game.rank, 42, WHITE, BOLD, "m")
            write(img, (center, 469), game.lp, 35, MUTED, align="m")
        else:
            draw.paste_emblem(img, game.emblem, (RIGHT - 40, top + size / 2), 96)
            write(img, (RIGHT - 96, top + 31), game.rank, 42, WHITE, BOLD, "r", max_width=RIGHT - 96 - x)
            write(img, (RIGHT - 96, top + 66), game.lp, 35, MUTED, align="r")
    elif game.position is not None and game.opponent is None:
        draw.paste_emblem(img, game.position, (RIGHT - 34, top + size / 2), 60)
    return img


# ── Alerte en game ──────────────────────────────────────────
@dataclass(frozen=True)
class LivePlayer:
    name: str  # vide si la phrase du message le dit déjà
    champion: str
    art: Image.Image | None
    emblem: Image.Image | None
    rank: str  # vide hors classée
    streak: str | None
    streak_color: Color
    side: Color | None  # couleur de l'équipe, si les joueurs suivis s'affrontent


def draw_live(players: list[LivePlayer], queue: str) -> Image.Image:
    alone = len(players) == 1
    row = 230 if alone else max(min(190, MAX_HEIGHT // len(players)), 130)
    img = draw.canvas(row * len(players), draw.BLUE)
    for i, player in enumerate(players):
        top = i * row
        draw.paste_art(img, player.art, (WIDTH * 35 // 100, top, WIDTH, top + row))
        if i:
            draw.box(img, (0, top - 2, WIDTH, top + 2), draw.INK, 1, 0)
        if player.side is not None:
            draw.box(img, (0, top + 2, 12, top + row - 2), player.side, 1, 0)
        middle = top + row / 2
        named = bool(player.name)
        used = write(
            img, (MARGIN, middle - 34), player.name or queue, 46 if named else 40,
            WHITE if named else MUTED, BOLD if named else TEXT, max_width=330,
        )  # fmt: skip
        if player.streak:
            draw.pill(img, (MARGIN + used + 20, middle - 36), player.streak, player.streak_color, 34)
        size = 104 if alone else 84
        write(
            img,
            (MARGIN - 3, middle + size * 0.52),
            player.champion.upper(),
            size,
            WHITE,
            TITLE,
            max_width=560,
        )
        if player.emblem is not None:
            draw.paste_emblem(img, player.emblem, (RIGHT - 60, middle - 16), row * 11 // 20)
        if player.rank:
            write(
                img, (RIGHT - 60, top + row - 24), player.rank, 42, WHITE, BOLD, "m", max_width=180, stroke=3
            )
    return img


# ── Récap de session ────────────────────────────────────────
def draw_session(
    label: str,
    player: str,
    color: Color,
    stats: list[Stat],
    games: list[tuple[bool, Image.Image | None]],
    art: Image.Image | None,
) -> Image.Image:
    img = draw.canvas(420, color)
    draw.paste_art(img, art)
    if player:
        write(img, (MARGIN, 66), label.upper(), 36, color, BOLD)
        write(img, (MARGIN - 2, 150), player, 92, WHITE, TITLE, max_width=700)
    else:  # envoyé au nom du joueur : son pseudo est déjà au-dessus
        write(img, (MARGIN - 2, 130), label.upper(), 92, color, TITLE, max_width=700)
    _stats(img, stats, 178)
    # Une icône par partie, dans l'ordre, soulignée en vert ou en rouge.
    gap = 10
    size = min(84, (RIGHT - MARGIN - gap * (len(games) - 1)) // len(games))
    for i, (win, icon) in enumerate(games):
        x = MARGIN + i * (size + gap)
        tint = WIN if win else LOSS
        draw.paste_icon(img, icon, (x, 310), size)
        if not win:
            draw.box(img, (x, 310, x + size, 310 + size), draw.INK, 0.45, 10)
        draw.box(img, (x, 310 + size - 9, x + size, 310 + size), tint, 1, 4)
    return img


# ── Bilan LP du jour ────────────────────────────────────────
@dataclass(frozen=True)
class LpRow:
    name: str
    record: str
    lp: int
    text: str


def draw_daily_lp(title: str, total: int, total_text: str, rows: list[LpRow]) -> Image.Image:
    top = 142
    columns, lines, height, width = _grid(len(rows), top, 92, 7)
    img = draw.canvas(top + lines * height + 24, signed_color(total))
    write(img, (MARGIN, 88), title.upper(), 62, WHITE, TITLE, max_width=620)
    write(img, (RIGHT, 92), total_text, 78, signed_color(total), BOLD, "r")
    most = max((abs(r.lp) for r in rows), default=0) or 1
    for i, row in enumerate(rows):
        x = MARGIN + (i // lines) * (width + 28)
        y = top + (i % lines) * height
        base = y + height * 0.56
        color = signed_color(row.lp)
        used = write(img, (x + width, base), row.text, 46, color, BOLD, "r")
        record = draw.text_width(row.record, 30) + 16
        name = write(img, (x, base), row.name, 44, WHITE, BOLD, max_width=width - used - record - 30)
        write(img, (x + name + 16, base), row.record, 30, MUTED)
        line = y + height * 0.76
        draw.bar(img, (x, line, x + width, line + 9), abs(row.lp) / most, color)
    return img


# ── Objectifs ───────────────────────────────────────────────
@dataclass(frozen=True)
class GoalRow:
    name: str
    current: str
    target: str
    current_emblem: Image.Image | None
    target_emblem: Image.Image | None
    color: Color
    percent: float | None
    note: str  # LP du jour, date limite


def draw_goals(title: str, rows: list[GoalRow]) -> Image.Image:
    """Jusqu'à 5 objectifs, un par ligne ; au-delà, deux colonnes de cases plus compactes."""
    top = 122 if title else 26
    max_one = 5
    # En deux colonnes, la note prend une ligne de plus dans la case.
    tallest, smallest = (
        (172, 104) if len(rows) <= max_one else (150, 136 if any(r.note for r in rows) else 104)
    )
    columns, lines, height, width = _grid(len(rows), top, tallest, max_one, smallest)
    img = draw.canvas(top + lines * height + 20, draw.BLUE)
    if title:
        _header(img, title, "Solo/Duo")
    draw_row = _goal_line if columns == 1 else _goal_cell
    for i, row in enumerate(rows):
        x = MARGIN + (i // lines) * (width + 28)
        y = top + (i % lines) * height
        draw.box(img, (x, y, x + width, y + height - 14), draw.PANEL, 0.05, 18)
        draw_row(img, row, (x, y, x + width, y + height - 14))
    return img


def _goal_head(img: Image.Image, row: GoalRow, left: float, right: float, base: float, size: int) -> None:
    """Pseudo à gauche, pourcentage à droite."""
    percent = "" if row.percent is None else f"{row.percent:.0%}"
    side = write(img, (right, base), percent, size, row.color, BOLD, "r")
    write(img, (left, base), row.name, size, WHITE, BOLD, max_width=right - left - side - 16)


def _goal_line(img: Image.Image, row: GoalRow, area: tuple[float, float, float, float]) -> None:
    """Un objectif sur toute la largeur, entre les emblèmes du rang actuel et du rang visé."""
    x, y, end, bottom = area
    height, middle = bottom - y, (y + bottom) / 2
    icon = min(round(height * 0.7), 100)
    draw.paste_emblem(img, row.current_emblem, (x + 16 + icon / 2, middle), icon)
    draw.paste_emblem(img, row.target_emblem, (end - 16 - icon / 2, middle), icon)
    left, right = x + icon + 36, end - icon - 36
    big, small = (42, 30) if height > 116 else (36, 28)
    _goal_head(img, row, left, right, middle - big * 0.45, big)
    draw.bar(img, (left, middle - 4, right, middle + 8), row.percent or 0, row.color)
    base = middle + 8 + small * 1.1
    target = write(img, (right, base), row.target, small, WHITE, BOLD, "r")
    text = " · ".join(part for part in (row.current, row.note) if part)
    write(img, (left, base), text, small, MUTED, max_width=right - left - target - 16)


def _goal_cell(img: Image.Image, row: GoalRow, area: tuple[float, float, float, float]) -> None:
    """Un objectif en demi-largeur : petits emblèmes à côté des rangs, pour laisser la place au texte."""
    x, y, end, bottom = area
    left, right, small, icon = x + 20, end - 20, 28, 36
    # Contenu centré dans la case, avec ou sans la ligne de la note.
    y += (bottom - y - (102 if row.note else 72)) / 2
    _goal_head(img, row, left, right, y + 25, 34)
    draw.bar(img, (left, y + 35, right, y + 43), row.percent or 0, row.color)
    base = y + 71
    if row.target_emblem is not None:
        draw.paste_emblem(img, row.target_emblem, (right - icon / 2, base - 9), icon)
        right -= icon + 8
    target = write(img, (right, base), row.target, small, WHITE, BOLD, "r")
    note_left = left
    if row.current_emblem is not None:
        draw.paste_emblem(img, row.current_emblem, (left + icon / 2, base - 9), icon)
        left += icon + 8
    write(img, (left, base), row.current, small, MUTED, max_width=right - left - target - 16)
    if row.note:
        write(img, (note_left, base + 30), row.note, 26, MUTED, max_width=end - 20 - note_left)


# ── Classement et awards ────────────────────────────────────
@dataclass(frozen=True)
class PodiumRow:
    name: str
    value: str
    detail: str


def podium_row_area(column: int, place: int) -> tuple[float, float, float, float]:
    """Ligne d'un podium : gauche, haut, droite, bas (aussi pour l'animation, voir highlights.py)."""
    width = (RIGHT - MARGIN - 28) / 2
    left, top = MARGIN + column * (width + 28), 234 + place * 82
    return left + 10, top, left + width - 10, top + 78


def draw_leaderboard(
    title: str,
    week: str,
    podiums: list[tuple[str, list[PodiumRow]]],
    empty: str,
    art: Image.Image | None,
) -> Image.Image:
    img = draw.canvas(520, draw.GOLD)
    draw.paste_art(img, art, (WIDTH * 45 // 100, 0, WIDTH, 300), 0.75)
    write(img, (MARGIN, 82), title.upper(), 66, WHITE, TITLE, max_width=RIGHT - MARGIN)
    write(img, (MARGIN, 128), week, 34, MUTED)
    width = (RIGHT - MARGIN - 28) / 2
    for column, (label, rows) in enumerate(podiums):
        x = MARGIN + column * (width + 28)
        draw.box(img, (x, 160, x + width, 490), draw.INK, 0.6, 20)
        draw.box(img, (x, 160, x + width, 490), draw.PANEL, 0.06, 20)
        write(img, (x + 24, 208), label.upper(), 32, MUTED, BOLD)
        if not rows:
            write(img, (x + 24, 290), empty, 36, MUTED)
        for i, row in enumerate(rows):
            y = 234 + i * 82
            color = draw.PODIUM[i]
            write(img, (x + 24, y + 52), str(i + 1), 62, color, TITLE)
            value = write(img, (x + width - 24, y + 48), row.value, 56, color if i == 0 else WHITE, BOLD, "r")
            write(img, (x + 74, y + 34), row.name, 38, WHITE, BOLD, max_width=width - value - 114)
            write(img, (x + 74, y + 64), row.detail, 28, MUTED)
    return img


def draw_awards(title: str, awards: list[tuple[str, str, str]]) -> Image.Image:
    """`awards` : (récompense, gagnant, valeur)."""
    top = 118
    img = draw.canvas(top + _awards_height(awards) + 20, draw.GOLD)
    _header(img, title)
    _award_boxes(img, awards, top)
    return img


AWARD_HEIGHT = 122


def _awards_height(awards: list[tuple[str, str, str]]) -> int:
    return math.ceil(len(awards) / 2) * AWARD_HEIGHT


def _award_boxes(img: Image.Image, awards: list[tuple[str, str, str]], top: int) -> None:
    """Deux cases par ligne."""
    height, width = AWARD_HEIGHT, (RIGHT - MARGIN - 20) / 2
    for i, (label, winner, value) in enumerate(awards):
        x = MARGIN + (i % 2) * (width + 20)
        y = top + (i // 2) * height
        draw.box(img, (x, y, x + width, y + height - 16), draw.PANEL, 0.06, 18)
        write(img, (x + 22, y + 40), label.upper(), 27, draw.GOLD, BOLD, max_width=width - 44)
        used = write(img, (x + width - 22, y + 84), value, 36, MUTED, BOLD, "r", max_width=width * 0.5)
        write(img, (x + 22, y + 84), winner, 40, WHITE, BOLD, max_width=width - used - 62)


# ── Récap de l'année ────────────────────────────────────────
@dataclass(frozen=True)
class SeasonRow:
    name: str
    rank: str
    flex: str
    record: str
    emblem: Image.Image | None
    color: Color


def draw_recap(
    title: str,
    subtitle: str,
    stats: list[Stat],
    awards: list[tuple[str, str, str]],
    art: Image.Image | None,
) -> Image.Image:
    top = 306
    img = draw.canvas(top + _awards_height(awards) + 12, draw.GOLD)
    draw.paste_art(img, art, (WIDTH * 40 // 100, 0, WIDTH, 300), 0.8)
    write(img, (MARGIN, 92), title.upper(), 78, WHITE, TITLE)
    write(img, (MARGIN, 138), subtitle, 34, MUTED)
    _stats(img, stats, 168, 118, 62)
    _award_boxes(img, awards, top)
    return img


def draw_season(title: str, rows: list[SeasonRow]) -> Image.Image:
    """Rang final de chacun : une ligne par joueur, deux colonnes au-delà de 7."""
    top, max_one = 116, 7
    columns, lines, height, width = _grid(len(rows), top, 88, max_one, 46)
    img = draw.canvas(top + lines * height + 20, draw.GOLD)
    _header(img, title, "Solo/Duo")
    for i, row in enumerate(rows):
        x = MARGIN + (i // lines) * (width + 28)
        y = top + (i % lines) * height
        draw.box(img, (x, y, x + width, y + height - 8), draw.PANEL, 0.05, 14)
        middle, icon = y + (height - 8) / 2, min(height - 14, 64)
        draw.paste_emblem(img, row.emblem, (x + 14 + icon / 2, middle), icon)
        left, right = x + icon + 28, x + width - 18
        big, small = (36, 27) if height >= 74 else (30, 0)  # longue liste : le rang seulement
        base = middle - 3 if small else middle + big * 0.35
        used = write(img, (right, base), row.rank, big, row.color, BOLD, "r", max_width=(right - left) * 0.6)
        write(img, (left, base), row.name, big, WHITE, BOLD, max_width=right - left - used - 16)
        if small:
            side = write(img, (right, base + 31), row.flex, small, MUTED, align="r")
            write(img, (left, base + 31), row.record, small, MUTED, max_width=right - left - side - 16)
    return img


# ── Historique ──────────────────────────────────────────────
@dataclass(frozen=True)
class HistoryRow:
    champion: str
    icon: Image.Image | None
    context: str
    kda: str
    score: str
    score_color: Color
    color: Color


def draw_history(player: str, record: str, rows: list[HistoryRow]) -> Image.Image:
    top, height = 122, 122
    img = draw.canvas(top + len(rows) * height + 12, draw.BLUE)
    side = write(img, (RIGHT, 84), record, 44, MUTED, BOLD, "r")
    write(img, (MARGIN, 86), player, 66, WHITE, TITLE, max_width=RIGHT - MARGIN - side - 30)
    for i, row in enumerate(rows):
        y = top + i * height
        draw.box(img, (MARGIN, y, RIGHT, y + height - 14), draw.PANEL, 0.05, 16)
        draw.box(img, (MARGIN, y, RIGHT, y + height - 14), row.color, 0.09, 16)
        draw.box(img, (MARGIN, y, MARGIN + 9, y + height - 14), row.color, 1, 4)
        draw.paste_icon(img, row.icon, (MARGIN + 26, y + 13), 82)
        write(img, (MARGIN + 130, y + 50), row.champion, 44, WHITE, BOLD, max_width=330)
        write(img, (MARGIN + 130, y + 87), row.context, 29, MUTED, max_width=360)
        write(img, (690, y + 69), row.kda, 48, WHITE, BOLD, "m")
        if row.score:
            write(img, (RIGHT - 28, y + 69), row.score, 48, row.score_color, BOLD, "r")
    return img


# ── Détails des équipes ─────────────────────────────────────
@dataclass(frozen=True)
class TeamRow:
    champion: str
    icon: Image.Image | None
    player: str  # pseudo d'un joueur suivi, vide sinon
    kda: str
    damage: int
    damage_text: str


@dataclass(frozen=True)
class Team:
    title: str
    color: Color
    kills: int
    rows: list[TeamRow]


def draw_teams(teams: list[Team], context: str) -> Image.Image:
    head = 62
    count = sum(len(t.rows) for t in teams)
    height = max(min((MAX_HEIGHT - 20 - head * len(teams)) // max(count, 1), 64), 44)
    img = draw.canvas(head * len(teams) + height * count + 20)
    most = max((r.damage for t in teams for r in t.rows), default=0) or 1
    y = 0
    for i, team in enumerate(teams):
        used = write(img, (MARGIN, y + 48), team.title.upper(), 40, team.color, BOLD)
        write(img, (MARGIN + used + 18, y + 48), f"{team.kills} kills", 32, MUTED)
        if i == 0:
            write(img, (RIGHT, y + 48), context, 30, MUTED, align="r")
        y += head
        for row in team.rows:
            if row.player:
                draw.box(img, (MARGIN - 14, y, RIGHT + 14, y + height - 4), team.color, 0.2, 12)
            middle = y + (height - 4) / 2
            size = height - 12
            draw.paste_icon(img, row.icon, (MARGIN, middle - size / 2), size, 8)
            x = MARGIN + size + 18
            x += write(
                img, (x, middle + 13), row.champion, 37, WHITE if row.player else (212, 217, 229), BOLD
            )
            if row.player:
                write(img, (x + 14, middle + 12), row.player, 30, team.color, BOLD, max_width=510 - x)
            write(img, (590, middle + 13), row.kda, 37, WHITE, BOLD, "m")
            draw.bar(img, (686, middle - 6, 866, middle + 6), row.damage / most, team.color)
            write(img, (RIGHT, middle + 12), row.damage_text, 34, WHITE, BOLD, "r")
            y += height
    return img


# ── Champion face à la moyenne ──────────────────────────────
@dataclass(frozen=True)
class AverageRow:
    label: str
    mine: str
    average: str
    ratio: float  # valeur du joueur / moyenne
    color: Color


def draw_champion(
    champion: str, player: str, reference: str, average: str, rows: list[AverageRow], art: Image.Image | None
) -> Image.Image:
    top, height = 218, 73
    bottom = top + len(rows) * height + 18
    img = draw.canvas(bottom, draw.BLUE)
    draw.paste_art(img, art, (WIDTH * 3 // 10, 0, WIDTH, 330))
    write(img, (MARGIN, 58), player, 40, MUTED, BOLD, max_width=500)
    write(img, (MARGIN - 4, 142), champion.upper(), 96, WHITE, TITLE, max_width=760)
    write(img, (MARGIN, 186), reference, 34, WHITE, stroke=2)
    write(img, (RIGHT, 186), average.upper(), 28, WHITE, align="r", stroke=2)
    draw.box(img, (MARGIN - 18, top - 10, RIGHT + 18, bottom - 14), draw.INK, 0.6, 20)
    left, right = 390, 800
    middle = (left + right) / 2
    for i, row in enumerate(rows):
        base = top + i * height + 47
        write(img, (MARGIN, base), row.label, 38, MUTED)
        write(img, (left - 30, base), row.mine, 46, row.color, BOLD, "r")
        # Barre depuis le centre (la moyenne) : à droite au-dessus, à gauche en dessous.
        y = base - 14
        draw.box(img, (left, y - 7, right, y + 7), draw.PANEL, 0.08, 7)
        reach = max(min((row.ratio - 1) * 2, 1), -1) * (right - left) / 2
        if abs(reach) >= 2:
            draw.box(
                img, (min(middle, middle + reach), y - 7, max(middle, middle + reach), y + 7), row.color, 1, 5
            )
        draw.box(img, (middle - 1.5, y - 15, middle + 1.5, y + 15), WHITE, 1, 0)
        write(img, (RIGHT, base), row.average, 40, MUTED, BOLD, "r")
    return img


# ── Profil ──────────────────────────────────────────────────
@dataclass(frozen=True)
class QueueBlock:
    label: str
    rank: str
    detail: str
    emblem: Image.Image | None


def _lp_line(img: Image.Image, title: str, changes: list[Stat], base: float) -> None:
    """Titre, variations et pic sur une ligne. Trop long : sans le titre, puis en plus petit."""

    def width(small: int) -> float:
        """Avec l'écart après chaque variation, sauf la dernière."""
        texts = (
            draw.text_width(c.label, small) + draw.text_width(c.value, small + 4, BOLD) + 38 for c in changes
        )
        return sum(texts) - 28

    x, small = float(MARGIN), 30
    title_width = draw.text_width(title, 32, BOLD) + 30
    if title_width + width(small) <= RIGHT - MARGIN:
        write(img, (x, base), title, 32, MUTED, BOLD)
        x += title_width
    while small > 22 and x + width(small) > RIGHT:
        small -= 1
    for change in changes:
        x += write(img, (x, base), change.label, small, MUTED) + 10
        x += write(img, (x, base), change.value, small + 4, change.color, BOLD) + 28


def draw_profile(
    name: str,
    level: str,
    icon: Image.Image | None,
    color: Color,
    queues: list[QueueBlock],
    stats: list[Stat],
    champions: list[tuple[Image.Image | None, int]],
    art: Image.Image | None,
    lp: tuple[str, list[Stat], Image.Image] | None,
) -> Image.Image:
    """`lp` : (titre, variations et pic, courbe), pour un joueur suivi."""
    base = 410 if stats else 290
    chart_top = base + 66
    img = draw.canvas(chart_top + lp[2].height // draw.SCALE + 10 if lp else base + 10, color)
    draw.paste_art(img, art, (WIDTH * 35 // 100, 0, WIDTH, 300), 0.8)
    draw.paste_icon(img, icon, (MARGIN, 32), 108, 18)
    write(img, (MARGIN + 132, 92), name, 68, WHITE, TITLE, max_width=480)
    write(img, (MARGIN + 132, 130), level, 34, MUTED)
    # Champions les plus joués, avec leur nombre de parties.
    for i, (champion, games) in enumerate(reversed(champions)):
        x = RIGHT - 84 - i * 96
        draw.paste_icon(img, champion, (x, 32), 84, 14)
        draw.pill(img, (x + 42, 132), f"×{games}", WHITE, 28, "m")
    width = (RIGHT - MARGIN - 20) / 2
    for i, queue in enumerate(queues):
        x = MARGIN + i * (width + 20)
        draw.box(img, (x, 162, x + width, 274), draw.INK, 0.6, 18)
        draw.box(img, (x, 162, x + width, 274), draw.PANEL, 0.06, 18)
        draw.paste_emblem(img, queue.emblem, (x + 62, 218), 96)
        left = x + (122 if queue.emblem is not None else 26)
        room = x + width - 20 - left
        label = write(img, (x + width - 20, 212), queue.label, 28, MUTED, BOLD, "r")
        write(img, (left, 214), queue.rank, 44, WHITE, BOLD, max_width=room - label - 12)
        write(img, (left, 252), queue.detail, 30, MUTED, max_width=room)
    if stats:
        _stats(img, stats, 290, 104, 48)
    if lp:
        title, changes, chart = lp
        _lp_line(img, title.upper(), changes, base + 38)
        img.paste(chart.convert("RGB"), (0, (chart_top - 14) * draw.SCALE), chart.getchannel("A"))
    return img
