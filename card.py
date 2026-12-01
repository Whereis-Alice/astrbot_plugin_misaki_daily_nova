from __future__ import annotations

import base64
import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ASSETS = Path(__file__).resolve().parent / "assets"
WIDTH = 960
RENDER_SCALE = 2
MAX_IMAGE_HEIGHT = 8000
CONTENT_X = 36
CONTENT_W = WIDTH - 2 * CONTENT_X
GAP = 16
PANEL_PAD = 30
PANEL_BODY = 87
CALENDAR_ROW_HEIGHT = 49
CALENDAR_ROW_GAP = 9
INK = "#203339"
MUTED = "#56666E"
RULE = "#DCE7E8"
SECTION_TITLES = {
    "hot": "B站热点",
    "anime": "今日新番",
    "news": "60s读懂世界",
    "tech": "IT资讯",
    "quote": "今日一言",
    "word": "每日英语",
}
LABELS = {"calendar": "摸鱼日历", **SECTION_TITLES}
PALETTES = {
    "calendar": ("#27675A", "#DDFAEF"),
    "hot": ("#9D4D68", "#FCE9F0"),
    "anime": ("#67508E", "#F2EAF9"),
    "news": ("#365C8D", "#E9F1FD"),
    "tech": ("#366588", "#E3F3F8"),
    "quote": ("#795783", "#F5EDF8"),
    "word": ("#446E54", "#E5F5EC"),
}
ICONS = {
    "calendar": "fish.png",
    "hot": "bilibili.png",
    "anime": "bgm.png",
    "news": "60.png",
    "tech": "it.png",
    "quote": "hitokoto.png",
}
STATUS_TEXT = {"empty": "今天暂无条目", "error": "数据源暂不可用"}
_NO_LINE_START = '，。；、：！？》〉」』】〕）］｝”’…·,.?!)":;'


def _pixels(*values: int) -> tuple[int, ...]:
    return tuple(value * RENDER_SCALE for value in values)


@lru_cache(maxsize=36)
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ASSETS / "NotoSansSC-Regular.otf"), size)


@lru_cache(maxsize=1)
def _masthead_font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ASSETS / "DailyMasthead.ttf"), 108 * RENDER_SCALE)


@lru_cache(maxsize=1)
def _phonetic_font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ASSETS / "NotoSans-Latin.ttf"), 23 * RENDER_SCALE)


@lru_cache(maxsize=len(ICONS))
def _section_icon(key: str) -> Image.Image:
    with Image.open(ASSETS / "icons" / ICONS[key]) as icon:
        return ImageOps.contain(
            icon.convert("RGBA"), _pixels(27, 27), Image.Resampling.LANCZOS
        )


def _text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    value: str,
    size: int,
    color: str = INK,
    *,
    anchor: str = "lt",
    weight: int = 0,
) -> None:
    draw.text(
        _pixels(*xy),
        value,
        font=_font(size * RENDER_SCALE),
        fill=color,
        anchor=anchor,
        stroke_width=weight * RENDER_SCALE,
    )


def _wrap(value: str, size: int, width: int, max_lines: int) -> list[str]:
    font = _font(size)
    tokens = re.findall(r"[A-Za-z0-9'-]+|.", " ".join(value.split()))
    lines = []
    line = ""
    for token in tokens:
        if font.getlength(line + token) <= width:
            line += token
            continue
        if token in _NO_LINE_START and line:
            token = line[-1] + token
            line = line[:-1]
        if line.strip():
            lines.append(line.strip())
        if font.getlength(token) <= width:
            line = token.lstrip()
            continue
        line = ""
        for char in token:
            if font.getlength(line + char) > width:
                lines.append(line)
                line = ""
            line += char
    if line.strip():
        lines.append(line.strip())
    if len(lines) <= max_lines:
        return lines
    last = lines[max_lines - 1].rstrip()
    while font.getlength(last + "…") > width:
        last = last[:-1]
    return [*lines[: max_lines - 1], last + "…"]


def _gradient(
    mode: str,
    size: tuple[int, int],
    top: str | tuple[int, ...],
    bottom: str | tuple[int, ...],
) -> Image.Image:
    strip_size = (1, size[1])
    ramp = Image.linear_gradient("L").resize(strip_size, Image.Resampling.BILINEAR)
    strip = Image.composite(
        Image.new(mode, strip_size, bottom), Image.new(mode, strip_size, top), ramp
    )
    return strip.resize(size, Image.Resampling.NEAREST)


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size[0] - 1, size[1] - 1), radius=radius * RENDER_SCALE, fill=255
    )
    return mask


def _glow(
    image: Image.Image,
    box: tuple[int, int, int, int],
    color: str,
    strength: int,
) -> None:
    x, y, width, height = _pixels(*box)
    mask = Image.radial_gradient("L").point(
        [round(strength * max(0, 1 - value / 178) ** 2) for value in range(256)]
    )
    image.paste(color, (x, y, x + width, y + height), mask.resize((width, height)))


def _frame(
    key: str, width: int, height: int, source: str = ""
) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    size = _pixels(width, height)
    frame = _pixels(5, 2, width - 6, height - 9)
    shadow = Image.new("L", size)
    ImageDraw.Draw(shadow).rounded_rectangle(
        _pixels(6, 7, width - 7, height - 5), radius=27 * RENDER_SCALE, fill=35
    )
    image = Image.new("RGBA", size, "#3E5464")
    image.putalpha(shadow.filter(ImageFilter.GaussianBlur(5 * RENDER_SCALE)))
    pane_size = (frame[2] - frame[0] + 1, frame[3] - frame[1] + 1)
    pane = _gradient("RGBA", pane_size, (255, 255, 255, 238), (255, 255, 255, 156))
    image.paste(pane, frame[:2], _rounded_mask(pane_size, 27))

    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(frame, radius=27 * RENDER_SCALE, outline="#FFFFFF", width=2)
    accent, tint = PALETTES[key]
    draw.rounded_rectangle(
        _pixels(PANEL_PAD, 21, PANEL_PAD + 46, 67),
        radius=15 * RENDER_SCALE,
        fill=tint,
    )
    if key in ICONS:
        icon = _section_icon(key)
        image.alpha_composite(
            icon,
            (53 * RENDER_SCALE - icon.width // 2, 44 * RENDER_SCALE - icon.height // 2),
        )
    else:
        _text(draw, (53, 44), "EN", 18, accent, anchor="mm", weight=1)
    label = LABELS[key]
    _text(draw, (91, 44), label, 28, INK, anchor="lm", weight=1)
    if source:
        source_width = width - 91 - PANEL_PAD - 22 - round(_font(28).getlength(label))
        if lines := _wrap(source, 17, source_width, 1):
            _text(draw, (width - PANEL_PAD, 44), lines[0], 17, MUTED, anchor="rm")
    return image, draw


def _countdown(item: dict) -> str:
    return "今天" if item["days_left"] == 0 else f"{item['days_left']} 天后"


def _calendar(
    festivals: list[dict], width: int = CONTENT_W, *, min_height: int = 0
) -> Image.Image:
    compact = width < CONTENT_W
    columns = 1 if compact else min(3, len(festivals))
    tile_gap = CALENDAR_ROW_GAP if compact else 13
    tile_width = (width - 2 * PANEL_PAD - (columns - 1) * tile_gap) // columns
    tile_height = CALENDAR_ROW_HEIGHT if compact else 65
    rows = (len(festivals) + columns - 1) // columns
    height = PANEL_BODY + rows * (tile_height + tile_gap) + 17
    image, draw = _frame("calendar", width, max(height, min_height))
    accent, tint = PALETTES["calendar"]
    for index, item in enumerate(festivals):
        row, column = divmod(index, columns)
        x = PANEL_PAD + column * (tile_width + tile_gap)
        y = PANEL_BODY + row * (tile_height + tile_gap)
        today = item["days_left"] == 0
        draw.rounded_rectangle(
            _pixels(x, y, x + tile_width, y + tile_height),
            radius=17 * RENDER_SCALE,
            fill=accent if today else tint,
        )
        color = "#FFFFFF" if today else accent
        center = y + tile_height // 2
        _text(draw, (x + 16, center), item["name"], 24, color, anchor="lm", weight=1)
        _text(
            draw,
            (x + tile_width - 16, center + 1),
            _countdown(item),
            21,
            color,
            anchor="rm",
        )
    return image


def _headline_rows(
    section: dict, width: int, size: int, marker: int, *, limit: int
) -> list[list[str]]:
    return [
        _wrap(item["title"], size, width - 2 * PANEL_PAD - marker, limit)
        for item in section["items"]
    ]


def _list_panel(
    key: str, section: dict, width: int = CONTENT_W, *, min_height: int = 0
) -> Image.Image:
    hot = key == "hot"
    marker = 51 if hot else 27
    size, line_height, spacing = 26, 37, 19
    rows = _headline_rows(section, width, size, marker, limit=4)
    height = (
        PANEL_BODY + sum(len(row) * line_height + spacing for row in rows) + 15
        if rows
        else 144
    )
    image, draw = _frame(key, width, max(height, min_height), section["source"])
    if not rows:
        _text(
            draw,
            (PANEL_PAD, PANEL_BODY),
            STATUS_TEXT.get(section["status"], "暂无条目"),
            24,
            MUTED,
        )
        return image

    accent, tint = PALETTES[key]
    y = PANEL_BODY
    for index, row in enumerate(rows):
        if hot:
            draw.rounded_rectangle(
                _pixels(PANEL_PAD, y - 2, PANEL_PAD + 33, y + 31),
                radius=11 * RENDER_SCALE,
                fill=tint,
            )
            _text(
                draw, (PANEL_PAD + 17, y + 15), str(index + 1), 20, accent, anchor="mm"
            )
        else:
            draw.ellipse(
                _pixels(PANEL_PAD + 2, y + 10, PANEL_PAD + 9, y + 17), fill=accent
            )
        for line in row:
            _text(draw, (PANEL_PAD + marker, y), line, size)
            y += line_height
        if index < len(rows) - 1:
            draw.line(
                _pixels(PANEL_PAD + marker, y + 3, width - PANEL_PAD, y + 3),
                fill=RULE,
                width=RENDER_SCALE,
            )
        y += spacing
    return image


def _cover(uri: str, size: tuple[int, int]) -> Image.Image | None:
    if not uri.startswith("data:image/jpeg;base64,"):
        return None
    try:
        with Image.open(
            BytesIO(base64.b64decode(uri.split(",", 1)[1], validate=True)),
            formats=("JPEG",),
        ) as image:
            return ImageOps.fit(image.convert("RGB"), size, Image.Resampling.LANCZOS)
    except (OSError, ValueError):
        return None


def _anime_panel(section: dict, show_covers: bool) -> Image.Image:
    items = section["items"]
    if not show_covers or not items:
        return _list_panel("anime", section)

    columns = 5
    gap = 16
    poster_w = (CONTENT_W - 2 * PANEL_PAD - gap * (columns - 1)) // columns
    poster_h = round(poster_w * 1.5)
    rows = [
        [
            (item, _wrap(item["title"], 20, poster_w, 3))
            for item in items[start : start + columns]
        ]
        for start in range(0, len(items), columns)
    ]
    row_heights = [
        poster_h + 28 + 24 * max(len(lines) for _, lines in row) for row in rows
    ]
    height = PANEL_BODY + sum(row_heights) + 10
    image, draw = _frame("anime", CONTENT_W, height, section["source"])
    poster_size = _pixels(poster_w, poster_h)
    mask = _rounded_mask(poster_size, 16)
    accent, tint = PALETTES["anime"]
    placeholder = _gradient("RGB", poster_size, "#D8D8F2", tint)
    y = PANEL_BODY
    for row, row_height in zip(rows, row_heights, strict=True):
        for column, (item, lines) in enumerate(row):
            x = PANEL_PAD + column * (poster_w + gap)
            cover = _cover(item.get("cover", ""), poster_size)
            poster = placeholder if cover is None else cover
            image.paste(poster, _pixels(x, y), mask)
            if cover is None:
                _text(
                    draw,
                    (x + poster_w // 2, y + poster_h // 2),
                    "暂无封面",
                    18,
                    accent,
                    anchor="mm",
                )
            for line_index, line in enumerate(lines):
                _text(
                    draw,
                    (x + poster_w // 2, y + poster_h + 12 + line_index * 24),
                    line,
                    20,
                    anchor="mt",
                )
        y += row_height
    return image


def _feature(key: str, section: dict) -> Image.Image:
    if not section["items"]:
        return _list_panel(key, section)
    item = section["items"][0]
    quote = key == "quote"
    text_x = PANEL_PAD + 66 if quote else PANEL_PAD + 20
    text_width = CONTENT_W - text_x - PANEL_PAD - 20
    size, line_height = (31, 45) if quote else (36, 48)
    lines = _wrap(item["title"], size, text_width, 4)
    meta = _wrap(item.get("meta", ""), 22, text_width, 2)
    phonetic = _wrap(item.get("phonetic", ""), 23, text_width, 2)
    height = (
        PANEL_BODY + len(lines) * line_height + (len(meta) + len(phonetic)) * 32 + 54
    )
    image, draw = _frame(key, CONTENT_W, height, section["source"])
    accent, tint = PALETTES[key]
    draw.rounded_rectangle(
        _pixels(PANEL_PAD, PANEL_BODY, CONTENT_W - PANEL_PAD, height - 26),
        radius=19 * RENDER_SCALE,
        fill=tint,
    )
    if quote:
        _text(draw, (PANEL_PAD + 11, PANEL_BODY + 11), "“", 50, accent)
    y = PANEL_BODY + 16
    for line in lines:
        _text(draw, (text_x, y), line, size, accent, weight=1)
        y += line_height
    for line in phonetic:
        draw.text(
            _pixels(text_x, y), line, font=_phonetic_font(), fill=MUTED, anchor="lt"
        )
        y += 32
    for line in meta:
        _text(draw, (text_x, y), line, 22, MUTED)
        y += 32
    return image


def _masthead(report: dict, portrait: Image.Image | None) -> Image.Image:
    width, height = CONTENT_W, 270
    size = _pixels(width, height)
    hero = _gradient("RGB", size, "#163746", "#164741")
    _glow(hero, (64, -142, 933, 499), "#5A71B2", 132)
    _glow(hero, (167, 13, 551, 302), "#55CAA9", 102)
    hero = hero.convert("RGBA")

    detail = Image.new("RGBA", size)
    ornament = ImageDraw.Draw(detail)
    for radius in (106, 126, 148):
        ornament.ellipse(
            _pixels(442 - radius, 150 - radius, 442 + radius, 150 + radius),
            outline=(190, 231, 228, 58),
            width=RENDER_SCALE,
        )
    for x, y, radius in ((346, 82, 3), (541, 62, 4), (568, 157, 2), (321, 191, 3)):
        ornament.ellipse(
            _pixels(x - radius, y - radius, x + radius, y + radius),
            fill=(215, 255, 236, 175),
        )
    hero.alpha_composite(detail)

    if portrait is not None:
        avatar = portrait.convert("RGBA")
        avatar.thumbnail(_pixels(234, 246), Image.Resampling.LANCZOS)
        hero.alpha_composite(
            avatar, (442 * RENDER_SCALE - avatar.width // 2, size[1] - avatar.height)
        )
    else:
        detail = Image.new("RGBA", size)
        ornament = ImageDraw.Draw(detail)
        ornament.ellipse(
            _pixels(355, 64, 529, 238),
            fill=(165, 234, 217, 23),
            outline=(174, 246, 219, 109),
            width=RENDER_SCALE,
        )
        outline = (
            (385, 170),
            (493, 109),
            (459, 195),
            (433, 174),
            (411, 191),
            (421, 153),
        )
        ornament.line(
            [_pixels(*point) for point in (*outline, outline[0])],
            fill="#AAEED6",
            width=3 * RENDER_SCALE,
            joint="curve",
        )
        ornament.line(
            [_pixels(*point) for point in ((421, 153), (493, 109), (433, 174))],
            fill="#AAEED6",
            width=2 * RENDER_SCALE,
            joint="curve",
        )
        hero.alpha_composite(detail)

    date_width, date_height = 216, 206
    date_x, date_y = width - date_width - 36, 32
    glass = _gradient(
        "RGBA",
        _pixels(date_width, date_height),
        (255, 255, 255, 47),
        (219, 253, 240, 19),
    )
    ImageDraw.Draw(glass).rounded_rectangle(
        (0, 0, glass.width - 1, glass.height - 1),
        radius=25 * RENDER_SCALE,
        outline=(231, 250, 248, 105),
        width=RENDER_SCALE,
    )
    date_box = _pixels(date_x, date_y, date_x + date_width, date_y + date_height)
    tile = Image.alpha_composite(hero.crop(date_box), glass)
    hero.paste(tile, date_box[:2], _rounded_mask(glass.size, 25))

    draw = ImageDraw.Draw(hero)
    _text(draw, (38, 42), "美咲", 25, "#BEF4DF", weight=1)
    draw.text(
        _pixels(35, 80), "日报", font=_masthead_font(), fill="#F5FFFA", anchor="lt"
    )
    draw.line(_pixels(38, 221, 234, 221), fill="#7FB9AC", width=RENDER_SCALE)

    day = report["day"]
    calendar = report["calendar"]
    center = date_x + date_width // 2
    _text(draw, (center, 52), day.strftime("%Y.%m"), 22, "#CBE7E4", anchor="mt")
    _text(draw, (center, 85), day.strftime("%d"), 74, "#FFFFFF", anchor="mt")
    draw.line(
        _pixels(center - 74, 165, center + 74, 165), fill="#8FB9B3", width=RENDER_SCALE
    )
    _text(draw, (center, 179), calendar["weekday"], 20, "#FFFFFF", anchor="mt")
    _text(draw, (center, 207), f"农历{calendar['lunar']}", 17, "#D1EDE7", anchor="mt")
    hero.putalpha(_rounded_mask(size, 29))
    ImageDraw.Draw(hero).rounded_rectangle(
        (0, 0, size[0] - 1, size[1] - 1),
        radius=29 * RENDER_SCALE,
        outline="#47716E",
        width=RENDER_SCALE,
    )
    return hero


def render_card(report: dict, portrait: Image.Image | None = None) -> bytes:
    """Render a daily edition as a local JPEG with a layered gradient layout."""
    festivals = report["calendar"]["festivals"]
    sections = report["sections"]
    rows = []
    hot = sections.get("hot")
    if festivals and hot is not None:
        calendar_width = round((CONTENT_W - GAP) * 0.4)
        hot_width = CONTENT_W - GAP - calendar_width
        calendar_height = (
            PANEL_BODY + len(festivals) * (CALENDAR_ROW_HEIGHT + CALENDAR_ROW_GAP) + 17
        )
        hot_panel = _list_panel("hot", hot, hot_width, min_height=calendar_height)
        rows.append(
            (
                _calendar(
                    festivals,
                    calendar_width,
                    min_height=hot_panel.height // RENDER_SCALE,
                ),
                hot_panel,
            )
        )
    elif festivals:
        rows.append((_calendar(festivals),))
    elif hot is not None:
        rows.append((_list_panel("hot", hot),))
    if "anime" in sections:
        rows.append(
            (_anime_panel(sections["anime"], report.get("show_anime_covers", True)),)
        )
    for key in ("news", "tech"):
        if key in sections:
            rows.append((_list_panel(key, sections[key]),))
    for key in ("quote", "word"):
        if key in sections:
            rows.append((_feature(key, sections[key]),))

    hero = _masthead(report, portrait)
    gap = GAP * RENDER_SCALE
    inset = CONTENT_X * RENDER_SCALE
    height = 2 * inset + hero.height + sum(row[0].height + gap for row in rows)
    canvas = _gradient("RGB", (WIDTH * RENDER_SCALE, height), "#DDEFEA", "#E8E2F1")
    _glow(canvas, (-420, -390, 1570, 1810), "#A1E4D7", 118)
    _glow(canvas, (287, height // RENDER_SCALE - 1320, 1300, 1580), "#D0BEF2", 122)
    canvas.paste(hero, (inset, inset), hero.getchannel("A"))
    y = inset + hero.height + gap
    for row in rows:
        x = inset
        for panel in row:
            canvas.paste(panel, (x, y), panel.getchannel("A"))
            x += panel.width + gap
        y += row[0].height + gap

    if height > MAX_IMAGE_HEIGHT:
        # Telegram photos require width plus height to stay within 10,000 pixels.
        canvas.thumbnail((canvas.width, MAX_IMAGE_HEIGHT), Image.Resampling.LANCZOS)

    with BytesIO() as buffer:
        canvas.save(
            buffer,
            format="JPEG",
            quality=95,
            optimize=True,
            progressive=True,
            subsampling=0,
        )
        return buffer.getvalue()


def render_text(report: dict, *, links_only: bool = False) -> str:
    day = report["day"].isoformat()
    calendar = report["calendar"]
    sections = report["sections"]
    parts = [f"日报 · {day}"]
    if not links_only:
        parts[0] += f"\n{calendar['weekday']} · 农历{calendar['lunar']}"
        if calendar["festivals"]:
            lines = [
                f"{item['name']} · {item['date']} · {_countdown(item)}"
                for item in calendar["festivals"]
            ]
            parts.append("\n".join(["【周末与节日】", *lines]))

    for key, title in SECTION_TITLES.items():
        section = sections.get(key)
        if not section:
            continue
        lines = []
        if links_only:
            links = {}
            for item in section["items"]:
                if item.get("url"):
                    links.setdefault(
                        item["url"], "本期早报原文" if key == "news" else item["title"]
                    )
            lines = [
                f"{label.replace('@', '＠')}\n{url.replace('@', '%40')}"
                for url, label in links.items()
            ]
            if not lines:
                continue
        else:
            for item in section["items"]:
                title_text = item["title"]
                if key == "word" and item.get("phonetic"):
                    title_text += f" · {item['phonetic']}"
                if key in {"quote", "word"} and item.get("meta"):
                    title_text += f" · {item['meta']}"
                lines.append(f"• {title_text.replace('@', '＠')}")
            if not lines:
                lines = [STATUS_TEXT.get(section["status"], "暂无条目")]
        parts.append("\n".join([f"【{title}】{section['source']}", *lines]))

    if links_only and len(parts) == 1:
        parts.append("当前栏目没有可用的原文链接。")
    return "\n\n".join(parts)


def render_text_pages(report: dict, *, links_only: bool = False) -> list[str]:
    """Keep a complete headline and URL together within common adapter text limits."""
    text = render_text(report, links_only=links_only)
    units = re.split(r"\n(?!https://)", text)
    pages = []
    current = ""
    for unit in units:
        if len(current) + len(unit) + 1 > 1500:
            pages.append(current.rstrip())
            current = unit
        else:
            current = f"{current}\n{unit}" if current else unit
    pages.append(current.rstrip())
    return pages
