#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Језгро игре: табла 15×15, валидација потеза и бодовање.

Користи артефакте претходних фаза:
  * data/board-layout.json                    — премијум поља (фаза 2)
  * data/letter-values.json                   — поени слова (фаза 2)
  * data/final-serbian-tile-distribution.json — расподела плочица (фаза 1)
  * lexicon статуси (фаза 3/3.5)              — преко убаченог lookup-а

Правила потеза (детаљно у docs/game-rules.md):
  * 1–7 плочица у једном реду или колони, на празна поља;
  * одиграна линија мора бити непрекидна (празнине попуњавају постојеће плочице);
  * први потез: ≥2 слова и покрива центар [7,7];
  * сваки следећи потез мора додиривати бар једну постојећу плочицу;
  * све настале речи (главна + укрштене, дужине ≥2) морају бити валидне у
    активном лексикону; бар једна нова реч мора настати;
  * бланко се полаже као изабрано слово и вреди 0 поена;
  * премијуми важе само за новоположене плочице; бинго (7 плочица) = +50.

Валидација речи НЕ иде кроз пуни validate_word (унос је већ канонска
ћирилица са плочица) него директно преко статуса у лексикону, са истом
семантиком режима као валидатор.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOARD_SIZE = 15
CENTER = (7, 7)
RACK_SIZE = 7
BINGO_BONUS = 50
BLANK = "?"


def load_letter_points():
    spec = json.loads((ROOT / "data" / "letter-values.json").read_text(encoding="utf-8"))
    return {t["letter"]: t["points"] for t in spec["letters"]}


def load_premiums():
    spec = json.loads((ROOT / "data" / "board-layout.json").read_text(encoding="utf-8"))
    prem = {}
    for typ, cells in spec["premium_squares"].items():
        for r, c in cells:
            prem[(r, c)] = typ
    return prem


def load_tile_distribution():
    spec = json.loads((ROOT / "data" / "final-serbian-tile-distribution.json")
                      .read_text(encoding="utf-8"))
    return {t["letter"]: t["count"] for t in spec["tiles"]}, spec.get("recommended_blank_tiles", 2)


LETTER_POINTS = load_letter_points()
PREMIUMS = load_premiums()


class MoveError(Exception):
    """Нелегалан потез; .code носи машински разлог."""

    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class Placement:
    """Полагање једне плочице: поље + слово; бланко носи is_blank=True."""
    row: int
    col: int
    letter: str          # канонско велико ћирилично слово (и за бланко)
    is_blank: bool = False

    @property
    def points(self):
        return 0 if self.is_blank else LETTER_POINTS[self.letter]


@dataclass
class PlacedTile:
    letter: str
    points: int


@dataclass
class MoveResult:
    placements: list
    words: list            # [(реч, поени)]
    score: int
    bingo: bool

    @property
    def main_word(self):
        return self.words[0][0] if self.words else ""


class Board:
    def __init__(self):
        self.grid = [[None] * BOARD_SIZE for _ in range(BOARD_SIZE)]

    def get(self, r, c):
        return self.grid[r][c]

    def is_empty(self):
        return all(cell is None for row in self.grid for cell in row)

    def place(self, placements):
        for p in placements:
            self.grid[p.row][p.col] = PlacedTile(p.letter, p.points)

    def __str__(self):
        rows = []
        for r in range(BOARD_SIZE):
            rows.append(" ".join(self.grid[r][c].letter if self.grid[r][c] else "·"
                                 for c in range(BOARD_SIZE)))
        return "\n".join(rows)


def _accepts(status, mode, allow_vulgar):
    beta_mode = mode in ("home", "beta")
    if status == "ok":
        return True
    if status == "home_only":
        return beta_mode
    if status == "vulgar":
        return beta_mode and allow_vulgar
    return False


def _collect_word(board, temp, r, c, dr, dc):
    """Максимални низ слова кроз (r,c) у смеру (dr,dc); враћа [(r,c,tile)]."""
    while 0 <= r - dr < BOARD_SIZE and 0 <= c - dc < BOARD_SIZE \
            and temp.get((r - dr, c - dc)):
        r, c = r - dr, c - dc
    cells = []
    while 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE and temp.get((r, c)):
        cells.append((r, c, temp[(r, c)]))
        r, c = r + dr, c + dc
    return cells


def _score_word(cells, new_cells):
    """Score one formed word.

    Premium squares are layout metadata, not tile state. They apply only for
    coordinates in ``new_cells``: the tiles placed in the current move. This
    keeps preview/validation side-effect free, and once a tile is committed to
    the board its occupied coordinate naturally stops being premium-active for
    later moves.
    """
    score = 0
    word_mult = 1
    for r, c, tile in cells:
        letter_mult = 1
        if (r, c) in new_cells:
            prem = PREMIUMS.get((r, c))
            if prem == "DL":
                letter_mult = 2
            elif prem == "TL":
                letter_mult = 3
            elif prem == "DW":
                word_mult *= 2
            elif prem == "TW":
                word_mult *= 3
        score += tile.points * letter_mult
    return score * word_mult


def validate_and_score(board, placements, word_status, mode="home",
                       allow_vulgar=False):
    """Валидира потез и рачуна поене; диже MoveError ако је нелегалан.

    word_status: callable(канонска реч) → 'ok'|'home_only'|'vulgar'|'review'|None
    """
    if not placements:
        raise MoveError("NO_TILES", "потез мора положити бар једну плочицу")
    if len(placements) > RACK_SIZE:
        raise MoveError("TOO_MANY_TILES", "највише 7 плочица по потезу")

    cells = [(p.row, p.col) for p in placements]
    if len(set(cells)) != len(cells):
        raise MoveError("DUPLICATE_CELL", "две плочице на истом пољу")
    for p in placements:
        if not (0 <= p.row < BOARD_SIZE and 0 <= p.col < BOARD_SIZE):
            raise MoveError("OUT_OF_BOARD", f"[{p.row},{p.col}]")
        if board.get(p.row, p.col) is not None:
            raise MoveError("CELL_OCCUPIED", f"[{p.row},{p.col}]")
        if p.letter not in LETTER_POINTS:
            raise MoveError("INVALID_LETTER", p.letter)

    rows = {p.row for p in placements}
    cols = {p.col for p in placements}
    if len(rows) > 1 and len(cols) > 1:
        raise MoveError("NOT_IN_LINE", "плочице морају бити у једном реду или колони")
    horizontal = len(rows) == 1 and (len(cols) > 1 or len(placements) == 1)

    # привремена слика табле: постојеће + нове плочице
    temp = {}
    for r in range(BOARD_SIZE):
        for c in range(BOARD_SIZE):
            if board.grid[r][c]:
                temp[(r, c)] = board.grid[r][c]
    new_cells = set()
    for p in placements:
        temp[(p.row, p.col)] = PlacedTile(p.letter, p.points)
        new_cells.add((p.row, p.col))

    # континуитет главне линије: између крајњих нових плочица не сме бити рупа
    if len(rows) == 1:
        r = next(iter(rows))
        c_lo, c_hi = min(p.col for p in placements), max(p.col for p in placements)
        for c in range(c_lo, c_hi + 1):
            if (r, c) not in temp:
                raise MoveError("GAP_IN_WORD", f"празно поље [{r},{c}] у линији потеза")
    if len(cols) == 1:
        c = next(iter(cols))
        r_lo, r_hi = min(p.row for p in placements), max(p.row for p in placements)
        for r in range(r_lo, r_hi + 1):
            if (r, c) not in temp:
                raise MoveError("GAP_IN_WORD", f"празно поље [{r},{c}] у линији потеза")

    first_move = board.is_empty()
    if first_move:
        if CENTER not in new_cells:
            raise MoveError("FIRST_MOVE_CENTER", "први потез мора покрити центар")
        if len(placements) < 2:
            raise MoveError("FIRST_MOVE_TWO_LETTERS", "први потез мора имати ≥2 слова")
    else:
        touches = any(
            0 <= r + dr < BOARD_SIZE and 0 <= c + dc < BOARD_SIZE
            and (r + dr, c + dc) in temp and (r + dr, c + dc) not in new_cells
            for (r, c) in new_cells
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        if not touches:
            raise MoveError("NOT_CONNECTED", "потез мора додиривати постојећу плочицу")

    # прикупи све настале речи: главна + укрштене (само нове, дужине ≥2)
    p0 = placements[0]
    main_dir = (0, 1) if horizontal else (1, 0)
    words = []
    main_cells = _collect_word(board, temp, p0.row, p0.col, *main_dir)
    if len(main_cells) >= 2:
        words.append(main_cells)
    cross_dir = (1, 0) if horizontal else (0, 1)
    for p in placements:
        cross = _collect_word(board, temp, p.row, p.col, *cross_dir)
        if len(cross) >= 2 and any((r, c) in new_cells for r, c, _ in cross):
            # укрштена реч кроз ово поље; главну не дуплирај
            if cross != main_cells:
                words.append(cross)
    if not words:
        raise MoveError("NO_WORD_FORMED", "потез не формира ниједну реч од ≥2 слова")

    scored = []
    total = 0
    for wcells in words:
        word = "".join(t.letter for _, _, t in wcells)
        status = word_status(word)
        if not _accepts(status, mode, allow_vulgar):
            raise MoveError("WORD_NOT_VALID",
                            f"{word} ({status or 'NOT_IN_LEXICON'})")
        pts = _score_word(wcells, new_cells)
        scored.append((word, pts))
        total += pts

    bingo = len(placements) == RACK_SIZE
    if bingo:
        total += BINGO_BONUS
    return MoveResult(placements=list(placements), words=scored,
                      score=total, bingo=bingo)
