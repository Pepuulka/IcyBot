"""Render a Hafez fortune as a PNG card for Vasl chat.

The card is drawn with Pillow: one couplet per row, right hemistich on the
right and left hemistich on the left, then the short reading at the bottom.
Persian text is shaped with ``arabic_reshaper`` and reordered with
``python-bidi`` because Pillow on Windows usually ships without libraqm.

The renderer never raises: if Pillow, a shaping library or a Persian font is
missing, it returns ``None`` so the caller can fall back to a text message.
"""
from __future__ import annotations

import io
from typing import List, Optional, Sequence, Tuple

try:  # Pillow is optional: the bot still works without it.
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover - Pillow missing
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # pragma: no cover - shaping libs missing
    arabic_reshaper = None  # type: ignore[assignment]
    get_display = None  # type: ignore[assignment]

CARD_WIDTH = 1080
PADDING = 56
COLUMN_GAP = 48

BACKGROUND = (247, 241, 227)
PANEL = (255, 252, 244)
INK = (32, 42, 36)
ACCENT = (122, 92, 46)
MUTED = (84, 94, 86)
LINE = (206, 192, 160)

_FONT_CANDIDATES = (
    "C:/Windows/Fonts/tahoma.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


def _find_font() -> Optional[str]:
    for path in _FONT_CANDIDATES:
        try:
            with open(path, "rb"):
                return path
        except OSError:
            continue
    return None


def _shape(text: str) -> str:
    """Join the Arabic letters and put them in visual order for Pillow."""
    if not text:
        return ""
    if arabic_reshaper is not None and get_display is not None:
        return get_display(arabic_reshaper.reshape(text))
    return text


def _wrap(draw: "ImageDraw.ImageDraw", text: str, font: "ImageFont.FreeTypeFont", width: int) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current: List[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        if current and draw.textlength(_shape(candidate), font=font) > width:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines


def _fit_font(
    draw: "ImageDraw.ImageDraw",
    lines: Sequence[str],
    font_path: str,
    width: int,
    start: int = 30,
    floor: int = 21,
) -> "ImageFont.FreeTypeFont":
    """Largest font size at which every line fits inside ``width``."""
    size = start
    while size > floor:
        font = ImageFont.truetype(font_path, size)
        if all(draw.textlength(_shape(line), font=font) <= width for line in lines):
            return font
        size -= 1
    return ImageFont.truetype(font_path, floor)


def render_fal_png(
    verses: Sequence[Tuple[str, str]],
    reading: str,
    *,
    title: str = "فال حافظ",
    footer: str = "حافظ شیرازی · تصحیح قزوینی–غنی",
) -> Optional[Tuple[bytes, int, int]]:
    """Draw the card and return ``(png_bytes, width, height)``.

    Returns ``None`` when the drawing stack is unavailable.
    """
    if Image is None or ImageDraw is None or ImageFont is None:
        return None
    font_path = _find_font()
    if not font_path:
        return None

    column_width = (CARD_WIDTH - 2 * PADDING - COLUMN_GAP) // 2
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    right_lines = [right for right, _ in verses]
    left_lines = [left for _, left in verses]
    verse_font = _fit_font(probe, right_lines + left_lines, font_path, column_width)
    reading_font = ImageFont.truetype(font_path, 27)
    title_font = ImageFont.truetype(font_path, 46)
    footer_font = ImageFont.truetype(font_path, 22)

    verse_height = int(verse_font.size * 1.95)
    reading_lines = _wrap(probe, reading, reading_font, CARD_WIDTH - 2 * PADDING - 40)
    reading_line_height = int(reading_font.size * 1.75)
    title_height = int(title_font.size * 1.35)
    footer_height = int(footer_font.size * 1.35)

    height = (
        PADDING + 18              # top margin inside the card
        + title_height            # title
        + 22                      # gap over the divider
        + len(verses) * verse_height
        + 26                      # gap under the verses
        + 30                      # gap under the divider
        + reading_line_height     # "تعبیر:" label
        + len(reading_lines) * reading_line_height
        + 30                      # gap above the footer
        + footer_height
        + PADDING                 # bottom margin
    )

    card = Image.new("RGB", (CARD_WIDTH, height), BACKGROUND)
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle(
        (20, 20, CARD_WIDTH - 20, height - 20),
        radius=28,
        fill=PANEL,
        outline=LINE,
        width=2,
    )

    y = PADDING + 18
    draw.text(
        (CARD_WIDTH / 2, y),
        _shape(title),
        font=title_font,
        fill=ACCENT,
        anchor="ma",
    )
    y += title_height + 22
    draw.line((PADDING + 24, y, CARD_WIDTH - PADDING - 24, y), fill=LINE, width=2)
    y += 10

    for right, left in verses:
        baseline = y + verse_height // 2
        draw.text(
            (CARD_WIDTH - PADDING, baseline),
            _shape(right),
            font=verse_font,
            fill=INK,
            anchor="rm",
        )
        draw.text(
            (PADDING, baseline),
            _shape(left),
            font=verse_font,
            fill=INK,
            anchor="lm",
        )
        y += verse_height

    y += 26
    draw.line((PADDING + 24, y, CARD_WIDTH - PADDING - 24, y), fill=LINE, width=1)
    y += 30

    draw.text(
        (CARD_WIDTH - PADDING, y),
        _shape("تعبیر:"),
        font=reading_font,
        fill=ACCENT,
        anchor="ra",
    )
    y += reading_line_height
    for line in reading_lines:
        draw.text(
            (CARD_WIDTH - PADDING, y),
            _shape(line),
            font=reading_font,
            fill=MUTED,
            anchor="ra",
        )
        y += reading_line_height

    y += 30
    draw.text(
        (CARD_WIDTH / 2, y),
        _shape(footer),
        font=footer_font,
        fill=MUTED,
        anchor="ma",
    )

    buffer = io.BytesIO()
    card.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), CARD_WIDTH, height
