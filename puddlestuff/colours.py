"""Colours puddletag paints itself, taken from the palette so the text on
them stays readable in a light or a dark desktop theme."""

from PyQt6.QtGui import QColor, QPalette

READABLE = 4.5  # WCAG 2.x's contrast for text

Role = QPalette.ColorRole

# kind: (hue, amount of it blended into the palette's Base)
HUES = {
    'added': ((255, 255, 0), 1.0),
    'edited': ((0, 255, 0), 1.0),
    'error': ((255, 0, 0), 1.0),
    'highlight': ((0, 255, 0), 1.0),
    'preview': ((0, 255, 0), 63 / 255),
    'removed': ((255, 0, 0), 1.0),
}

# What older versions saved without anyone picking it: (section, key) ->
# the values that count as not saved.
UNPICKED = {
    ('extendedtags', 'add'): ([0, 255, 0], [255, 255, 0]),
    ('extendedtags', 'edit'): ([0, 255, 0], [255, 255, 0]),
    ('extendedtags', 'remove'): ([255, 0, 0],),
    ('table', 'preview_color'): ([192, 255, 192],),
}


def luminance(colour):
    """WCAG 2.x relative luminance of an opaque colour."""

    def linear(channel):
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(colour.red()) + 0.7152 * linear(colour.green()) + 0.0722 * linear(colour.blue())


def contrast(a: QColor, b: QColor) -> float:
    """WCAG 2.x contrast ratio of two colours, from 1 to 21."""
    lighter, darker = sorted((luminance(a), luminance(b)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _blend(base: QColor, hue, amount: float) -> QColor:
    return QColor(*(round(b + (h - b) * amount) for b, h in zip(base.getRgb()[:3], hue)))


def _toward(kind, palette):
    """The hue and amount a kind is blended with."""
    if kind == 'selection':
        highlight = palette.color(Role.Highlight)
        return highlight.getRgb()[:3], 0.25
    return HUES[kind]


def derived(kind: str, palette: QPalette) -> QColor:
    """The palette's Base blended toward the kind's hue, as far as the
    palette's Text still reads on it."""
    base = palette.color(Role.Base)
    text = palette.color(Role.Text)
    hue, amount = _toward(kind, palette)
    colour = _blend(base, hue, amount)
    while contrast(colour, text) < READABLE and amount > 0:
        amount = max(amount - 0.05, 0)
        colour = _blend(base, hue, amount)
    return colour


def readable_text(background: QColor, palette: QPalette):
    """None when the palette's Text reads on the background; otherwise
    black or white, whichever has the higher contrast with it."""
    if contrast(background, palette.color(Role.Text)) >= READABLE:
        return None
    black, white = QColor(0, 0, 0), QColor(255, 255, 255)
    return black if contrast(background, black) >= contrast(background, white) else white


def saved(cparser, section, key):
    """The colour saved under section/key; None when there is none, it
    isn't three numbers or it is a value older versions saved without
    anyone picking it."""
    value = cparser.get(section, key, None, True)
    try:
        red, green, blue = value
        value = [int(red), int(green), int(blue)]
    except TypeError, ValueError:
        return None
    red, green, blue = value
    if (section, key) == ('table', 'selected_color'):
        if red == green == blue:
            return None
    elif value in UNPICKED.get((section, key), ()):
        return None
    return QColor(red, green, blue)
