"""WCAG 2.x contrast, used to pick each team chip's text color at build time (frontend §6.4).

Hardcoding white fails on Carolina (#0085CA, 4.03:1), New Orleans (#D3BC8D, 1.85:1) and Miami
(#008E97, 3.95:1). The better of white and the page's dark ink is used when it reaches 4.5:1;
otherwise the chip falls back to an outlined style with page-colored text.
"""

from __future__ import annotations

WHITE = "#FFFFFF"
DARK = "#0B1A14"
AA_NORMAL = 4.5


def _channel(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def ratio(fg: str, bg: str) -> float:
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def chip_text(bg: str) -> tuple[str, str]:
    """Return (mode, text_color). mode is 'fill' or 'outline'."""
    w, d = ratio(WHITE, bg), ratio(DARK, bg)
    best, best_ratio = (WHITE, w) if w >= d else (DARK, d)
    if best_ratio >= AA_NORMAL:
        return "fill", best
    return "outline", "#F2F7F4"
