"""Draw the icons: lines on a grid of 24, turned into the closed shapes that icon-foundry needs.

    pip install skia-pathops fonttools
    python draw.py
"""

from pathlib import Path

import pathops
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path

LINE = 2
#: The shapes are computed larger, because Skia rounds the curves of small ones.
SCALE = 128


def circle(x, y, r):
    return f"M{x - r} {y}A{r} {r} 0 1 1 {x + r} {y}A{r} {r} 0 1 1 {x - r} {y}Z"


def rays(x, y, start, end, angles):
    from math import cos, radians, sin

    return "".join(
        f"M{x + start * cos(radians(a)):.3f} {y + start * sin(radians(a)):.3f}"
        f"L{x + end * cos(radians(a)):.3f} {y + end * sin(radians(a)):.3f}"
        for a in angles
    )


# Each icon is a list of steps, in order: a line (its path, and its width if it is not LINE),
# "fill" a shape, or "cut" a line out of what is already drawn.
ICONS = {
    # The marks of the map.
    "battle": [
        "M3.5 3L18 17.5M20.5 3L6 17.5",
        "M13.8 18.7L19.2 13.3M10.2 18.7L4.8 13.3",
        ("fill", circle(19.4, 18.9, 1.9) + circle(4.6, 18.9, 1.9)),
    ],
    "conflict": [
        "M12 2.5L14.3 7.2L19.2 5L17.4 9.9L21.8 12.3L17.2 14.4L18.6 19.3L14 17.4L12 21.8"
        "L9.8 17.4L5.2 19.3L6.8 14.4L2.2 12.3L6.6 9.9L4.8 5L9.7 7.2Z",
        ("fill", circle(12, 12.2, 2)),
    ],
    "treaty": [
        "M12 21H6A2 2 0 0 1 4 19V5A2 2 0 0 1 6 3H16A2 2 0 0 1 18 5V9",
        "M8 7.5H14M8 11.5H11",
        circle(17, 15, 3),
        "M15.2 17.8V22L17 20.8L18.8 22V17.8",
    ],
    "revolution": [
        "M6 11V6.6A1.55 1.55 0 0 1 9.1 6.6V5A1.55 1.55 0 0 1 12.2 5V5A1.55 1.55 0 0 1 15.3 5"
        "V6.4A1.55 1.55 0 0 1 18.4 6.4V12C18.4 14.5 16.5 15.5 16.5 17.5V21.5H8.5V17.5"
        "C8.5 15.5 6 14.5 6 11Z",
        "M9.1 6.5V9.5M12.2 5V9.5M15.3 6V9.5",
        "M6 10.5H12.2A1.6 1.6 0 0 1 12.2 13.7H10.5",
    ],
    "epidemic": [
        circle(12, 12, 5),
        rays(12, 12, 5, 8.6, range(0, 360, 45)),
        ("fill", "".join(circle(*p, 1.5) for p in (
            (21, 12), (3, 12), (12, 21), (12, 3),
            (18.36, 18.36), (5.64, 5.64), (18.36, 5.64), (5.64, 18.36)))),
        ("fill", circle(10.7, 11, 1) + circle(13.5, 13.2, 1)),
    ],
    "earthquake": [
        "M2 12H5.5L7.5 7.5L10.5 18.5L13.5 3.5L16.5 15.5L18.3 12H22",
    ],
    "volcano": [
        "M2.5 21L8.8 11.5H15.2L21.5 21Z",
        "M9 15.2L10.7 13.4L12.3 15.6L14 13.4L15.2 14.8",
        "M12 8V3M8 7.5L5.8 4.5M16 7.5L18.2 4.5",
    ],
    "flood": [
        "M3.5 10.5L12 3L20.5 10.5",
        "M6 8.7V13.5M18 8.7V13.5",
        "M2.5 17C4.1 15.6 5.7 15.6 7.25 17S10.4 18.4 12 17S15.2 15.6 16.75 17S19.9 18.4 21.5 17",
        "M2.5 21C4.1 19.6 5.7 19.6 7.25 21S10.4 22.4 12 21S15.2 19.6 16.75 21S19.9 22.4 21.5 21",
    ],
    "power": [
        "M3 9.5L12 3.5L21 9.5Z",
        "M6 13V17M10 13V17M14 13V17M18 13V17",
        "M3 21H21",
    ],
    "works": [
        "M10.6 3H13.4L18 20H6Z",
        "M3 20.5H21",
        "M9.2 9H14.8M7.8 14.5H16.2",
    ],
    "company": [
        "M4 21V5A2 2 0 0 1 6 3H12A2 2 0 0 1 14 5V21",
        "M14 9.5H18A2 2 0 0 1 20 11.5V21",
        "M2.5 21H21.5",
        "M8 7.5H10M8 11.5H10M8 15.5H10M17 13.5V13.6M17 17V17.1",
    ],
    # The themes.
    "elections": [
        "M6.5 11H5L3 14V19A2 2 0 0 0 5 21H19A2 2 0 0 0 21 19V14L19 11H17.5",
        "M3.2 14.2H20.8",
        "M7.5 13.5V4A1 1 0 0 1 8.5 3H15.5A1 1 0 0 1 16.5 4V13.5",
        "M10 8L11.5 9.5L14 6.8",
    ],
    "laws": [
        "M12 3V21M7.5 21H16.5M4.5 6.5H19.5",
        "M5.5 6.5L2.5 14A3 3 0 0 0 8.5 14ZM18.5 6.5L15.5 14A3 3 0 0 0 21.5 14Z",
        "M3 14H8M16 14H21",
    ],
    "public-money": [
        "M3 6A5.5 2.75 0 1 1 14 6A5.5 2.75 0 1 1 3 6Z",
        "M3 6V16.5C3 18 5.2 19.2 8 19.25M14 6V8.5",
        "M3 11.2C3 12.6 5 13.7 7.5 13.9",
        "M10 14A5.5 2.75 0 1 1 21 14A5.5 2.75 0 1 1 10 14Z",
        "M10 14V18.5A5.5 2.75 0 0 0 21 18.5V14",
    ],
    "relations": [
        "M12 20.5L8.5 3.5M12 20.5L15.5 3.5M7.5 21H16.5",
        "M8.5 3.5C6.5 5 4.8 2.8 2.5 4.2L4 11.2C6.3 9.8 8 12 10 10.6",
        "M15.5 3.5C17.5 5 19.2 2.8 21.5 4.2L20 11.2C17.7 9.8 16 12 14 10.6",
    ],
    "migrations": [
        circle(8.5, 6.5, 3.5),
        "M2.5 20.5V19A5 5 0 0 1 7.5 14H9.5A5 5 0 0 1 12 14.7",
        "M12.5 19H21M17.5 15.5L21 19L17.5 22.5",
    ],
    "society": [
        circle(12, 8, 3),
        "M6.5 20.5V19A4.5 4.5 0 0 1 11 14.5H13A4.5 4.5 0 0 1 17.5 19V20.5",
        "M6.2 4.6A2.5 2.5 0 0 0 5.6 9.3M2 16.5V16A3.5 3.5 0 0 1 4.8 12.6",
        "M17.8 4.6A2.5 2.5 0 0 1 18.4 9.3M22 16.5V16A3.5 3.5 0 0 0 19.2 12.6",
    ],
    "resources": [
        "M5 3H19M5 21H19",
        "M6 3V21M18 3V21",
        "M12 7.5C13.8 9.8 15 11.3 15 13A3 3 0 0 1 9 13C9 11.3 10.2 9.8 12 7.5Z",
    ],
    "environment": [
        "M20.5 3.5C21 13 17.5 19 11.5 19C7.5 19 5 16.3 5 13C5 7 11 4 20.5 3.5Z",
        "M3 21.5C5 16.5 9 12.5 14 10",
    ],
    "economy": [
        "M3 3.5V18.5A2 2 0 0 0 5 20.5H21",
        "M7.5 15.5L11.5 11L14.5 13.5L20 7.5",
        "M15.8 7H20.5V11.7",
    ],
    "climate": [
        "M7 13.8V5.5A2.75 2.75 0 0 1 12.5 5.5V13.8A4.4 4.4 0 1 1 7 13.8Z",
        ("fill", circle(9.75, 17.2, 1.8)),
        "M9.75 9V17",
        "M16.5 5H20M16.5 9H18.5M16.5 13H20",
    ],
    "health": [
        "M12 20.5C6.5 16.5 3 13 3 8.8A4.6 4.6 0 0 1 12 7.2A4.6 4.6 0 0 1 21 8.8"
        "C21 13 17.5 16.5 12 20.5Z",
        "M12 10.8V15.8M9.5 13.3H14.5",
    ],
    "security": [
        "M12 2.8L19.5 5.5V11.5C19.5 16.2 16.5 19.5 12 21.3C7.5 19.5 4.5 16.2 4.5 11.5V5.5Z",
        "M8.7 11.8L11.2 14.3L15.5 9.5",
    ],
    "languages": [
        "M5.9 15.4L3.5 17.5V5.5A2 2 0 0 1 5.5 3.5H13.5A2 2 0 0 1 15.5 5.5V6.5",
        "M10.5 10H18.5A2 2 0 0 1 20.5 12V21L17 18H10.5A2 2 0 0 1 8.5 16V12A2 2 0 0 1 10.5 10Z",
        "M12.2 14H16.8",
    ],
    "agriculture": [
        "M12 21.5V9",
        "M12 9C9.6 7.4 9.6 4.6 12 2.5C14.4 4.6 14.4 7.4 12 9Z",
        "M12 14.5C8.4 14.5 6.2 12.3 6.2 8.7C9.8 8.7 12 10.9 12 14.5Z"
        "M12 14.5C15.6 14.5 17.8 12.3 17.8 8.7C14.2 8.7 12 10.9 12 14.5Z",
        "M12 20C8.4 20 6.2 17.8 6.2 14.2C9.8 14.2 12 16.4 12 20Z"
        "M12 20C15.6 20 17.8 17.8 17.8 14.2C14.2 14.2 12 16.4 12 20Z",
    ],
    "employment": [
        "M5 7.5H19A2 2 0 0 1 21 9.5V18A2 2 0 0 1 19 20H5A2 2 0 0 1 3 18V9.5A2 2 0 0 1 5 7.5Z",
        "M8.5 7V5.5A2 2 0 0 1 10.5 3.5H13.5A2 2 0 0 1 15.5 5.5V7",
        "M3.3 13H20.7M12 12V14.6",
    ],
    "education": [
        "M2.5 9.5L12 4.5L21.5 9.5L12 14.5Z",
        "M6.5 12V17C9.5 19.8 14.5 19.8 17.5 17V12",
        "M21.5 9.8V15.5",
    ],
    "sanctions": [
        circle(12, 12, 9),
        "M5.8 5.8L18.2 18.2",
    ],
    "trade": [
        "M3 14.5H21L18.8 20.5H5.6Z",
        "M5.5 14V9.5H11.5V14M11.5 9.5V5H17.5V14M11.5 9.5H17.5",
    ],
    # The logo in one colour.
    "logo": [
        circle(12, 9.5, 7),
        "M5 9.5H19",
        "M12 2.5C8.4 6.5 8.4 12.5 12 16.5C15.6 12.5 15.6 6.5 12 2.5Z",
        "M3 21H21",
        ("cut", circle(15.5, 21, 1), 4),
        ("fill", circle(15.5, 21, 2)),
    ],
}


def shape(d, width=None):
    path = pathops.Path()
    parse_path(d, path.getPen(glyphSet=None))
    path = path.transform(SCALE, 0, 0, SCALE, 0, 0)
    if width:
        path.stroke(width * SCALE, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    path.convertConicsToQuads(0.25)
    path.simplify(fix_winding=True)
    return path


def draw(steps):
    result = pathops.Path()
    for step in steps:
        action, d, *width = ("line", step) if isinstance(step, str) else step
        operation = pathops.PathOp.DIFFERENCE if action == "cut" else pathops.PathOp.UNION
        line = None if action == "fill" else (width or [LINE])[0]
        # One line at a time: together, those that meet can lose a side.
        for part in [d] if line is None else [f"M{part}" for part in d.split("M")[1:]]:
            result = pathops.op(result, shape(part, line), operation, fix_winding=True)
    pen = SVGPathPen(None, ntos=lambda number: f"{number:.3f}".rstrip("0").rstrip("."))
    result.transform(1 / SCALE, 0, 0, 1 / SCALE, 0, 0).draw(pen)
    return pen.getCommands()


if __name__ == "__main__":
    folder = Path(__file__).with_name("regular")
    folder.mkdir(exist_ok=True)
    for name, steps in ICONS.items():
        (folder / f"{name}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
            f'fill="currentColor"><path d="{draw(steps)}"/></svg>\n'
        )
