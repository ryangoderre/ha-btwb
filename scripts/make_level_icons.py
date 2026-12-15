"""Make crisp icons for the 9 Fitness Level types from a picture of them.

Usage:
  python3 make_level_icons.py <picture> <output dir>
  python3 make_level_icons.py --from-svg <dir of fox-black.svg ...> <output dir>

The picture is BTWB's 3x3 chart of the types (orange icons on white, name and
level range under each, Fox to Dragon in reading order). --from-svg rebuilds
the outputs from SVGs this script made earlier, without the picture.

Each icon is traced to vector outlines with potrace, so it's sharp at any
size. Written to the output dir (put it in /config/www/btwb/):
  btwb-icons.js      an icon set for Home Assistant: btwb:rabbit, btwb:fox ...
                     btwb:dragon.
                     The integration loads it when it's there; icons are drawn
                     in the theme's text colour (white on dark, black on light)
  grizzly-white.svg  plain images, always white / always black
  grizzly-black.svg

The icons are BTWB's artwork: keep them local, don't commit them. The rabbit
(levels 0-9, which BTWB leaves blank) is this project's own drawing in the
same style, so it's included below and added to every icon set.
Needs Pillow and the potrace program (in the Home Assistant image:
``apk add potrace``).
"""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

TYPES = ["fox", "wolf", "cheetah", "tiger", "lion", "grizzly", "griffin", "phoenix", "dragon"]
SCALE = 4  # upsample before thresholding so the traced curves are smooth
STYLES = {"-white": "path{fill:#fff}", "-black": "path{fill:#000}"}
# Levels 0-9: a rabbit, drawn for this project (fill rule nonzero: solids
# clockwise, cut-outs anticlockwise), on a 300x300 grid.
RABBIT_VIEWBOX = "0 0 300 300"
RABBIT_PATH = (
    "M82 4 L110 10 L132 56 L140 134 L102 142 L78 78 L70 24 Z "
    "M230 24 L222 78 L198 142 L160 134 L168 56 L190 10 L218 4 Z "
    "M98 122 L150 110 L202 122 L248 156 L264 204 L242 250 L188 284 L150 298 L112 284 L58 250 L36 204 L52 156 Z "
    "M134 264 L148 264 L148 282 L136 282 Z "
    "M164 282 L152 282 L152 264 L166 264 Z "
    "M92 76 L108 126 L122 124 L120 80 L106 36 L90 28 Z "
    "M210 28 L194 36 L180 80 L178 124 L192 126 L208 76 Z "
    "M134 148 L150 168 L166 148 L150 126 Z "
    "M62 182 L100 170 L134 186 L136 174 L100 156 L58 168 Z "
    "M242 168 L200 156 L164 174 L166 186 L200 170 L238 182 Z "
    "M92 214 L120 210 L128 188 L76 194 Z "
    "M224 194 L172 188 L180 210 L208 214 Z "
    "M150 244 L176 220 L124 220 Z "
    "M146 260 L154 260 L154 244 L146 244 Z "
    "M132 286 L168 286 L172 260 L128 260 Z "
    "M52 232 L104 236 L98 226 L44 214 Z "
    "M256 214 L202 226 L196 236 L248 232 Z "
    "M76 258 L106 252 L104 244 L62 244 Z "
    "M238 244 L196 244 L194 252 L224 258 Z"
)
_TOKEN_RE = re.compile(r"[MmLlCcZz]|-?(?:\d+\.?\d*|\.\d+)")


def _ink(rgb: tuple[int, int, int]) -> float:
    """How much of a pixel is icon colour: 0 for white or black text, 1 for orange."""
    r, g, b = rgb
    return max(0.0, min(1.0, (r - b - 20) / 150))  # orange ~ (230, 80, 40)


def _runs(flags: list[bool], min_gap: int) -> list[tuple[int, int]]:
    """Index ranges where flags is True, merging gaps shorter than min_gap."""
    runs: list[list[int]] = []
    for i, on in enumerate(flags):
        if on:
            if runs and i - runs[-1][1] <= min_gap:
                runs[-1][1] = i
            else:
                runs.append([i, i])
    return [(a, b) for a, b in runs]


def cut(picture: str) -> dict[str, Image.Image]:
    """Each icon from the 3x3 picture as a square greyscale coverage mask."""
    img = Image.open(picture).convert("RGB")
    w, h = img.size
    px = img.load()
    ink = [[_ink(px[x, y]) > 0.5 for x in range(w)] for y in range(h)]

    cols = _runs([any(ink[y][x] for y in range(h)) for x in range(w)], min_gap=20)
    rows = _runs([any(row) for row in ink], min_gap=20)
    if len(cols) != 3 or len(rows) != 3:
        sys.exit(f"Expected a 3x3 grid of icons, found {len(cols)} columns x {len(rows)} rows")

    masks = {}
    for i, name in enumerate(TYPES):
        (x0, x1), (y0, y1) = cols[i % 3], rows[i // 3]
        xs = [x for x in range(x0, x1 + 1) if any(ink[y][x] for y in range(y0, y1 + 1))]
        ys = [y for y in range(y0, y1 + 1) if any(ink[y][x0:x1 + 1])]
        bx0, bx1, by0, by1 = xs[0], xs[-1], ys[0], ys[-1]
        side = max(bx1 - bx0, by1 - by0) + 1
        mask = Image.new("L", (side, side), 0)
        ox, oy = (side - (bx1 - bx0 + 1)) // 2, (side - (by1 - by0 + 1)) // 2
        mpx = mask.load()
        for y in range(by0, by1 + 1):
            for x in range(bx0, bx1 + 1):
                mpx[x - bx0 + ox, y - by0 + oy] = round(_ink(px[x, y]) * 255)
        masks[name] = mask
    return masks


def flatten(svg: str) -> tuple[str, str]:
    """One path ``d`` with potrace's group transform applied, and its viewBox.

    Home Assistant icons are a bare path + viewBox, so the
    ``translate(0,H) scale(s,-s)`` that potrace puts on its group is baked
    into the coordinates (absolute: x*s, H-y*s; relative: dx*s, -dy*s).
    """
    view_box = re.search(r'viewBox="([^"]+)"', svg).group(1)
    tx, ty, sx, sy = map(float, re.search(
        r"translate\(([-\d.]+),([-\d.]+)\)\s*scale\(([-\d.]+),([-\d.]+)\)", svg).groups())
    out: list[str] = []
    for d in re.findall(r'<path d="([^"]+)"', svg):
        cmd, i = "", 0
        for tok in _TOKEN_RE.findall(d):
            if tok.isalpha():
                cmd, i = tok, 0
                out.append(tok)
                continue
            v, is_x = float(tok), i % 2 == 0
            if cmd.isupper():
                v = tx + v * sx if is_x else ty + v * sy
            else:
                v = v * (sx if is_x else sy)
            out.append(f"{v:.1f}".rstrip("0").rstrip("."))
            i += 1
    return " ".join(out).replace(" -", "-"), view_box


def _icon_js(icons: dict[str, tuple[str, str]]) -> str:
    entries = ",\n".join(
        f'  {name}: {{ path: "{d}", viewBox: "{vb}" }}' for name, (d, vb) in icons.items()
    )
    return f"""// BTWB Fitness Level type icons: btwb:fox ... btwb:dragon.
// Made by ha-btwb's scripts/make_level_icons.py from BTWB's artwork.
const ICONS = {{
{entries}
}};
window.customIcons = window.customIcons || {{}};
window.customIcons.btwb = {{
  getIcon: async (name) => ICONS[name],
  getIconList: async () => Object.keys(ICONS).map((name) => ({{ name }})),
}};
"""


def trace(mask: Image.Image) -> str:
    """Trace a coverage mask to an SVG: one path group, square viewBox, no fill."""
    big = mask.resize((mask.width * SCALE, mask.height * SCALE), Image.BICUBIC)
    # potrace traces black: icon pixels (high coverage) become black.
    bitmap = big.point(lambda v: 0 if v >= 128 else 255).convert("1")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "icon.pbm"
        bitmap.save(src)
        svg = subprocess.run(
            ["potrace", "--svg", "--turdsize", "8", "--alphamax", "0.55",
             "--opttolerance", "0.2", "--output", "-", str(src)],
            check=True, capture_output=True, text=True,
        ).stdout
    svg = svg[svg.index("<svg"):]  # drop the XML prolog, DOCTYPE and comment
    svg = re.sub(r'\s(width|height)="[^"]*"', "", svg, count=2)  # size comes from <img>
    svg = re.sub(r"<metadata>.*?</metadata>\s*", "", svg, flags=re.S)
    return svg.replace(' fill="#000000"', "")


def main(argv: list[str]) -> None:
    if len(argv) == 3 and argv[0] == "--from-svg":
        svgs = {n: (Path(argv[1]) / f"{n}-black.svg").read_text() for n in TYPES}
        out = Path(argv[2])
    elif len(argv) == 2:
        if not shutil.which("potrace"):
            sys.exit("potrace not found (in the Home Assistant image: apk add potrace)")
        svgs = {name: trace(mask) for name, mask in cut(argv[0]).items()}
        out = Path(argv[1])
    else:
        sys.exit(__doc__)
    out.mkdir(parents=True, exist_ok=True)
    icons = {"rabbit": (RABBIT_PATH, RABBIT_VIEWBOX)}
    for suffix, style in STYLES.items():
        (out / f"rabbit{suffix}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{RABBIT_VIEWBOX}">'
            f'<style>{style}</style><path d="{RABBIT_PATH}"/></svg>'
        )
    for name, svg in svgs.items():
        svg = re.sub(r"<style>.*?</style>", "", svg)
        for suffix, style in STYLES.items():
            (out / f"{name}{suffix}.svg").write_text(svg.replace(">", f"><style>{style}</style>", 1))
        icons[name] = flatten(svg)
    (out / "btwb-icons.js").write_text(_icon_js(icons))
    print(f"Wrote {len(icons)} icons to {out}: btwb-icons.js and -white / -black SVGs")


if __name__ == "__main__":
    main(sys.argv[1:])
