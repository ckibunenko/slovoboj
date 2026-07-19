#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Генерише share/бренд слике из палете игре (style.css):

  * web/share-card.png (1200×630) — OG слика за линк preview: плочице које
    исписују РЕЧМЕЧ на зеленој табли, са стварним поенима слова;
  * web/app-icon.png (256×256) — иконица: једна плочица са словом Р.

Покретање:  python3 scripts/generate_share_assets.py
Захтева Pillow и Georgia фонт (macOS Supplemental; исти серифни фонт који
користи и сајт за наслове).
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from game_engine import LETTER_POINTS  # noqa: E402

# палета из web/style.css
BOARD_GREEN = (46, 83, 57)        # --board-bg / --accent
BOARD_GREEN_DARK = (33, 62, 42)
TILE_FACE = (247, 232, 197)       # --tile
TILE_FACE_LIGHT = (252, 242, 216)
TILE_EDGE = (217, 193, 136)       # --tile-edge
TILE_TEXT = (58, 45, 19)          # --tile-text
CREAM = (244, 239, 230)           # --bg
GOLD = (222, 185, 96)

GEORGIA_BOLD = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
GEORGIA = "/System/Library/Fonts/Supplemental/Georgia.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def vertical_gradient(size, top, bottom):
    w, h = size
    img = Image.new("RGB", size)
    for y in range(h):
        t = y / max(1, h - 1)
        img.paste(tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)),
                  (0, y, w, y + 1))
    return img


def tile_image(letter, size, radius=None, with_points=True):
    """Једна плочица (RGBA) у стилу сталка из игре."""
    radius = radius or size // 7
    s4 = size * 4  # цртамо крупно па смањујемо (глатке ивице)
    r4 = radius * 4
    img = Image.new("RGBA", (s4, s4), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # тело: благи вертикални градијент светло→основно
    grad = vertical_gradient((s4, s4), TILE_FACE_LIGHT, TILE_FACE)
    mask = Image.new("L", (s4, s4), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, s4 - 1, s4 - 1), radius=r4, fill=255)
    img.paste(grad, (0, 0), mask)
    # доња „дебљина” плочице + ивица
    draw.rounded_rectangle((0, 0, s4 - 1, s4 - 1), radius=r4,
                           outline=TILE_EDGE, width=max(4, s4 // 56))
    bottom = Image.new("RGBA", (s4, s4), (0, 0, 0, 0))
    ImageDraw.Draw(bottom).rounded_rectangle(
        (0, s4 - s4 // 9, s4 - 1, s4 - 1), radius=r4,
        fill=TILE_EDGE + (110,))
    img = Image.alpha_composite(img, bottom)
    draw = ImageDraw.Draw(img)
    # слово
    letter_font = font(GEORGIA_BOLD, int(s4 * 0.58))
    bbox = draw.textbbox((0, 0), letter, font=letter_font)
    lw, lh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((s4 - lw) / 2 - bbox[0], (s4 - lh) / 2 - bbox[1] - s4 * 0.03),
              letter, font=letter_font, fill=TILE_TEXT)
    # поени у углу
    if with_points and letter in LETTER_POINTS:
        pts = str(LETTER_POINTS[letter])
        pts_font = font(GEORGIA_BOLD, int(s4 * 0.17))
        pb = draw.textbbox((0, 0), pts, font=pts_font)
        draw.text((s4 - (pb[2] - pb[0]) - s4 * 0.09,
                   s4 - (pb[3] - pb[1]) - pb[1] - s4 * 0.1),
                  pts, font=pts_font, fill=TILE_TEXT)
    return img.resize((size, size), Image.LANCZOS)


def share_card():
    W, H = 1200, 630
    img = vertical_gradient((W, H), BOARD_GREEN, BOARD_GREEN_DARK).convert("RGBA")
    draw = ImageDraw.Draw(img)
    # дискретна мрежа табле у позадини
    cell = 78
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for x in range(0, W + cell, cell):
        gd.line([(x, 0), (x, H)], fill=(255, 255, 255, 14), width=2)
    for y in range(0, H + cell, cell):
        gd.line([(0, y), (W, y)], fill=(255, 255, 255, 14), width=2)
    img = Image.alpha_composite(img, grid)
    draw = ImageDraw.Draw(img)
    # плочице РЕЧМЕЧ, благо заротиране, са сенком
    word = "РЕЧМЕЧ"
    tile_size = 150
    gap = 16
    rots = (-3.5, 2.5, -1.5, 3.0, -2.5, 2.0)
    total = len(word) * tile_size + (len(word) - 1) * gap
    x0 = (W - total) // 2
    ty = 175
    for i, ch in enumerate(word):
        tile = tile_image(ch, tile_size)
        rot = tile.rotate(rots[i], expand=True, resample=Image.BICUBIC)
        # сенка од заротиране плочице
        shadow = Image.new("RGBA", rot.size, (0, 0, 0, 0))
        alpha = rot.split()[3].point(lambda a: int(a * 0.45))
        shadow.paste((10, 20, 12, 255), (0, 0), alpha)
        shadow = shadow.filter(ImageFilter.GaussianBlur(9))
        px = x0 + i * (tile_size + gap) - (rot.width - tile_size) // 2
        py = ty - (rot.height - tile_size) // 2
        img.alpha_composite(shadow, (px + 4, py + 12))
        img.alpha_composite(rot, (px, py))
    draw = ImageDraw.Draw(img)
    # поднаслов
    sub = "Српска игра речи на ћирилици"
    sub_font = font(GEORGIA, 44)
    sb = draw.textbbox((0, 0), sub, font=sub_font)
    draw.text(((W - (sb[2] - sb[0])) / 2 - sb[0], 405), sub,
              font=sub_font, fill=CREAM)
    # златна линија + позив
    cta = "Без налога — играш одмах"
    cta_font = font(GEORGIA, 30)
    cb = draw.textbbox((0, 0), cta, font=cta_font)
    cw = cb[2] - cb[0]
    cy = 505
    draw.line([(W / 2 - cw / 2 - 130, cy + 21), (W / 2 - cw / 2 - 28, cy + 21)],
              fill=GOLD + (170,), width=2)
    draw.line([(W / 2 + cw / 2 + 28, cy + 21), (W / 2 + cw / 2 + 130, cy + 21)],
              fill=GOLD + (170,), width=2)
    draw.text((W / 2 - cw / 2 - cb[0], cy), cta, font=cta_font,
              fill=GOLD + (235,))
    return img.convert("RGB")


def app_icon(size=256):
    """Иконица: једна плочица Р на зеленој заобљеној позадини."""
    s4 = size * 4
    img = vertical_gradient((s4, s4), BOARD_GREEN, BOARD_GREEN_DARK).convert("RGBA")
    mask = Image.new("L", (s4, s4), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, s4 - 1, s4 - 1), radius=s4 // 5, fill=255)
    img.putalpha(mask)
    tile = tile_image("Р", int(s4 * 0.62)).rotate(
        -4, expand=True, resample=Image.BICUBIC)
    shadow = Image.new("RGBA", tile.size, (0, 0, 0, 0))
    alpha = tile.split()[3].point(lambda a: int(a * 0.5))
    shadow.paste((10, 20, 12, 255), (0, 0), alpha)
    shadow = shadow.filter(ImageFilter.GaussianBlur(s4 // 60))
    px = (s4 - tile.width) // 2
    py = (s4 - tile.height) // 2
    img.alpha_composite(shadow, (px + s4 // 90, py + s4 // 45))
    img.alpha_composite(tile, (px, py))
    return img.resize((size, size), Image.LANCZOS)


def main():
    out_card = ROOT / "web" / "share-card.png"
    share_card().save(out_card, optimize=True)
    print(f"✓ {out_card.relative_to(ROOT)}")
    out_icon = ROOT / "web" / "app-icon.png"
    app_icon().save(out_icon, optimize=True)
    print(f"✓ {out_icon.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
