"""Text measurement with real font metrics, so layout does not guess how a line wraps.

Adapted from upstream renderer/measure.py (MIT, see LICENSES/upstream-deck-generator-MIT.txt and NOTICE.md).
RJL changes: the RJL font pair (Cambria titles, Calibri body) with their metric-compatible stand-ins
(Caladea, Carlito); search paths limited to system font folders; no module-level mutable state besides caches.
"""
import functools
import glob
import os

try:
    from PIL import ImageFont
except ImportError:  # measurement falls back to estimates
    ImageFont = None

LINE = 1.2  # single-spacing line pitch as a multiple of the font size

_DIRS = ["/usr/share/fonts", "/usr/local/share/fonts", "/System/Library/Fonts", "/Library/Fonts", "C:/Windows/Fonts",
         "/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts"]
_FILES = {
    "calibri": (["Calibri.ttf", "calibri.ttf", "Carlito-Regular.ttf", "LiberationSans-Regular.ttf"],
                ["Calibri Bold.ttf", "calibrib.ttf", "Carlito-Bold.ttf", "LiberationSans-Bold.ttf"]),
    "cambria": (["Cambria.ttf", "cambria.ttc", "Caladea-Regular.ttf", "LiberationSerif-Regular.ttf"],
                ["Cambria Bold.ttf", "cambriab.ttf", "Caladea-Bold.ttf", "LiberationSerif-Bold.ttf"]),
}


@functools.lru_cache(maxsize=None)
def _find(name):
    for d in _DIRS:
        if not os.path.isdir(d):
            continue
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
        hits = glob.glob(os.path.join(d, "**", name), recursive=True)
        if hits:
            return hits[0]
    return None


@functools.lru_cache(maxsize=None)
def _font(family, bold):
    if ImageFont is None:
        return None
    for n in _FILES.get((family or "calibri").lower(), _FILES["calibri"])[1 if bold else 0]:
        p = _find(n)
        if p:
            return ImageFont.truetype(p, 200)
    return None


def width_pt(text, family, size, bold=False):
    f = _font(family, bold)
    if f is None:
        return len(text) * size * (0.52 if bold else 0.48)
    return f.getlength(text) * size / 200.0


def wrap(text, width_in, family, size, bold=False):
    """Greedy word wrap, as PowerPoint does inside a text box. Returns the lines."""
    width = width_in * 72.0
    lines, cur = [], ""
    for word in (text or "").split(" "):
        cand = (cur + " " + word) if cur else word
        if cur and width_pt(cand, family, size, bold) > width + 0.01:
            lines.append(cur)
            cur = word
        else:
            cur = cand
    lines.append(cur)
    return lines


@functools.lru_cache(maxsize=None)
def line_pitch(family, bold=False):
    f = _font(family, bold)
    if f is None:
        return LINE
    a, d = f.getmetrics()
    return max(LINE, (a + d) / 200.0)


def height(text, width_in, family, size, bold=False, spacing=1.0):
    """Height in inches of one paragraph."""
    return len(wrap(text, width_in, family, size, bold)) * size * line_pitch(family, bold) * spacing / 72.0


def fit(paragraphs, width_in, height_in, family, size, min_size, bold=False, gap_pt=0.0):
    """Largest size (0.5 pt steps, not below min_size) at which the paragraphs fit width x height.
    Returns (size, fits)."""
    while True:
        h = sum(height(t, width_in, family, size, bold) for t in paragraphs) + gap_pt * max(0, len(paragraphs) - 1) / 72.0
        if h <= height_in:
            return size, True
        if size - 0.5 < min_size:
            return size, False
        size -= 0.5


def real_metrics():
    return _font("calibri", False) is not None and _font("cambria", True) is not None
