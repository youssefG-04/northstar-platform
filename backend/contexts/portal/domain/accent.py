"""The agency's accent colour, adjusted until it is readable (DESIGN_SYSTEM §9): the text on an accent button reaches
4.5:1, and so do links in the accent on every surface they sit on (page, cards, tinted rows)."""

import colorsys
import re

WHITE, INK = (255, 255, 255), (18, 17, 16)  # the text on the accent, light and dark (design tokens)
# The surfaces furthest from the text's own lightness in each theme (design tokens: bg-subtle and bg-hover)
LIGHT_SURFACES, DARK_SURFACES = ((0xEB, 0xEA, 0xE5), (0xF1, 0xF0, 0xEC)), ((0x2B, 0x2B, 0x28), (0x24, 0x24, 0x22))
Rgb = tuple[int, int, int]


def parse(value: str) -> Rgb | None:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return None
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def _luminance(colour: Rgb) -> float:
    def part(c: int) -> float:
        x = c / 255
        return x / 12.92 if x <= 0.04045 else float(((x + 0.055) / 1.055) ** 2.4)

    r, g, b = (part(c) for c in colour)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: Rgb, b: Rgb) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _adjusted(colour: Rgb, against: tuple[Rgb, ...], step: float) -> str:
    hue, light, saturation = colorsys.rgb_to_hls(*(c / 255 for c in colour))
    while min(contrast(colour, background) for background in against) < 4.5:
        if light + step < 0.0 or light + step > 1.0:
            break  # pure black or white: as far as the colour goes
        light += step
        r, g, b = colorsys.hls_to_rgb(hue, light, saturation)
        colour = round(r * 255), round(g * 255), round(b * 255)
    return "#{:02x}{:02x}{:02x}".format(*colour)


def tones(colour: Rgb) -> tuple[str, str]:
    """(light theme: under white text and on light surfaces; dark theme: under dark text and on dark surfaces)."""
    return _adjusted(colour, (WHITE, *LIGHT_SURFACES), -0.01), _adjusted(colour, (INK, *DARK_SURFACES), 0.01)
