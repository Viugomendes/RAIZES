"""Draws the portraits and the "photos" of the invented family.

Simple flat illustrations made with Pillow: nobody real is ever shown, and
there are no picture files to keep in the repository. The same person always
looks the same, in the portrait and in every photo.
"""
import hashlib
import io
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageOps

SCALE = 2  # everything is drawn twice as big and then reduced: soft edges

SKINS = ("#f3d0b0", "#e8b98f", "#d9a074", "#c08457", "#a06a43", "#7d4f32")
HAIRS = ("#2b211c", "#3d2a1f", "#5a3a26", "#7a4b2a", "#1f1b1a")
DARK_HAIRS = ("#2b211c", "#1f1b1a")  # they stand out on the darker skins
GREY_HAIRS = ("#c9c3ba", "#a59e95", "#b7b0a6")
CLOTHES = ("#c8553d", "#3f5a36", "#2f5d73", "#d9a441", "#7b4b66", "#5b7f95", "#b5651d", "#6f8f5f")
BACKDROPS = ("#e6dcc6", "#d6e0cd", "#f0d9c4", "#cfdde2", "#ead3cf", "#dcd6e4")

INK = "#2a2622"


@dataclass(frozen=True)
class Look:
    """What a person looks like."""

    skin: str
    hair: str
    style: str  # short, side, curly, long, bob, bun or bald
    clothes: str
    backdrop: str
    glasses: bool = False
    beard: bool = False
    is_child: bool = False


def _mix(colour: str, other: str, share: float) -> str:
    first, second = ([int(value[index : index + 2], 16) for index in (1, 3, 5)] for value in (colour, other))
    return "#{:02x}{:02x}{:02x}".format(*(round(a + (b - a) * share) for a, b in zip(first, second)))


def look_of(identifier: str, sex: str, age: int) -> Look:
    """The look of a person, always the same for the same identifier."""
    digest = hashlib.sha256(identifier.encode()).digest()

    def pick(options, position):
        return options[digest[position] % len(options)]

    if age < 12:
        styles = ("bob", "curly", "bun") if sex == "f" else ("short", "curly", "side")
    elif age >= 60:
        styles = ("bun", "bob", "curly") if sex == "f" else ("bald", "side", "short")
    else:
        styles = ("long", "bob", "curly", "bun", "long") if sex == "f" else ("short", "side", "curly")
    skin = pick(SKINS, 0)
    hairs = GREY_HAIRS if age >= 60 else DARK_HAIRS if skin in SKINS[3:] else HAIRS
    return Look(
        skin=skin,
        hair=pick(hairs, 1),
        style=pick(styles, 2),
        clothes=pick(CLOTHES, 3),
        backdrop=pick(BACKDROPS, 4),
        glasses=digest[5] % (2 if age >= 60 else 4) == 0 and age >= 12,
        beard=sex == "m" and age >= 25 and digest[6] % 3 == 0,
        is_child=age < 12,
    )


class _Pen:
    """Draws in the coordinates of the final picture."""

    def __init__(self, width: int, height: int, background: str):
        self.size = (width, height)
        self.image = Image.new("RGB", (width * SCALE, height * SCALE), background)
        self.draw = ImageDraw.Draw(self.image)

    @staticmethod
    def _big(values):
        return [value * SCALE for value in values]

    def oval(self, x, y, rx, ry, fill):
        self.draw.ellipse(self._big((x - rx, y - ry, x + rx, y + ry)), fill=fill)

    def box(self, left, top, right, bottom, fill, radius=0):
        self.draw.rounded_rectangle(self._big((left, top, right, bottom)), radius=radius * SCALE, fill=fill)

    def shape(self, points, fill):
        self.draw.polygon([(x * SCALE, y * SCALE) for x, y in points], fill=fill)

    def line(self, points, fill, width):
        self.draw.line(
            [(x * SCALE, y * SCALE) for x, y in points], fill=fill, width=max(1, round(width * SCALE)), joint="curve"
        )

    def arc(self, x, y, rx, ry, start, end, fill, width):
        self.draw.arc(
            self._big((x - rx, y - ry, x + rx, y + ry)), start, end, fill=fill, width=max(1, round(width * SCALE))
        )

    def png(self, old: bool = False) -> bytes:
        image = self.image.resize(self.size, Image.Resampling.LANCZOS)
        if old:  # a photo from long ago
            image = ImageOps.colorize(ImageOps.grayscale(image), "#33241a", "#f7ead2", mid="#a58a6a")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def _hair_behind(pen: _Pen, x, y, r, look: Look):
    """What is seen behind the head and the shoulders."""
    if look.style == "long":
        pen.box(x - 1.12 * r, y - 0.9 * r, x + 1.12 * r, y + 1.95 * r, look.hair, radius=0.8 * r)
    elif look.style == "bob":
        pen.box(x - 1.16 * r, y - 0.8 * r, x + 1.16 * r, y + 1.05 * r, look.hair, radius=0.7 * r)
    elif look.style == "bun":
        pen.oval(x, y - 1.32 * r, 0.42 * r, 0.4 * r, look.hair)


def _head(pen: _Pen, x, y, r, look: Look):
    """A head of radius r with its centre at (x, y)."""
    shade = _mix(look.skin, "#7a3b22", 0.22)
    if look.style == "curly":
        for dx, dy, size in (
            (-0.95, -0.1, 0.36), (-0.92, -0.55, 0.4), (-0.58, -0.92, 0.42), (-0.05, -1.08, 0.44),
            (0.5, -0.96, 0.42), (0.9, -0.58, 0.4), (0.96, -0.12, 0.36),
        ):  # fmt: skip
            pen.oval(x + dx * r, y + dy * r, size * r, size * r, look.hair)
    elif look.style == "bald":
        pen.oval(x - 0.88 * r, y + 0.02 * r, 0.24 * r, 0.42 * r, look.hair)
        pen.oval(x + 0.88 * r, y + 0.02 * r, 0.24 * r, 0.42 * r, look.hair)
    else:
        pen.oval(x, y - 0.2 * r, 1.06 * r, 1.0 * r, look.hair)
    for side in (-1, 1):
        pen.oval(x + side * 0.9 * r, y + 0.2 * r, 0.16 * r, 0.22 * r, shade)
    top = y if look.style == "bald" else y + 0.1 * r
    pen.oval(x, top, 0.88 * r, (0.98 if look.style == "bald" else 0.88) * r, look.skin)
    pen.oval(x, y + 0.35 * r, 0.76 * r, 0.76 * r, look.skin)

    if look.beard:
        pen.draw.chord(
            pen._big((x - 0.78 * r, y - 0.42 * r, x + 0.78 * r, y + 1.16 * r)), 8, 172, fill=look.hair
        )
        pen.oval(x, y + 0.58 * r, 0.3 * r, 0.17 * r, look.skin)
    if look.style in ("side", "long"):  # a lock over the forehead
        pen.draw.chord(pen._big((x - 0.98 * r, y - 1.14 * r, x + 0.86 * r, y + 0.2 * r)), 160, 318, fill=look.hair)
    elif look.style == "bob":
        pen.draw.chord(pen._big((x - 0.9 * r, y - 1.12 * r, x + 0.9 * r, y + 0.42 * r)), 196, 344, fill=look.hair)

    blush = _mix(look.skin, "#d9583f", 0.28)
    for side in (-1, 1):
        pen.oval(x + side * 0.5 * r, y + 0.44 * r, 0.16 * r, 0.1 * r, blush)
        pen.oval(x + side * 0.33 * r, y + 0.14 * r, 0.075 * r, 0.1 * r, INK)
        pen.arc(x + side * 0.34 * r, y - 0.02 * r, 0.17 * r, 0.13 * r, 205, 335, _mix(look.hair, INK, 0.4), 0.055 * r)
    pen.arc(x, y + 0.28 * r, 0.09 * r, 0.09 * r, 20, 160, shade, 0.05 * r)
    pen.arc(x, y + 0.42 * r, 0.27 * r, 0.24 * r, 20, 160, "#8a3324", 0.065 * r)
    if look.glasses:
        for side in (-1, 1):
            pen.arc(x + side * 0.34 * r, y + 0.14 * r, 0.25 * r, 0.23 * r, 0, 360, INK, 0.05 * r)
        pen.arc(x, y + 0.13 * r, 0.1 * r, 0.06 * r, 190, 350, INK, 0.05 * r)


@lru_cache(maxsize=128)
def portrait(look: Look) -> bytes:
    """Head and shoulders, 400 x 400."""
    pen = _Pen(400, 400, look.backdrop)
    pen.oval(200, 205, 168, 168, _mix(look.backdrop, "#ffffff", 0.4))
    x, y, r = 200, (190 if look.is_child else 175), (84 if look.is_child else 80)
    _hair_behind(pen, x, y, r, look)
    pen.oval(x, 408, 146 if not look.is_child else 122, 128, look.clothes)
    pen.box(x - 27, y + 50, x + 27, y + 116, _mix(look.skin, "#7a3b22", 0.22), radius=22)
    pen.oval(x, y + 110, 40, 21, look.skin)
    _head(pen, x, y, r, look)
    return pen.png()


def _person(pen: _Pen, x, ground, height, look: Look, gown=False, dress=None):
    """A whole person standing on the ground, `height` tall."""
    r = height * (0.15 if look.is_child else 0.105)
    head_y = ground - height + 1.15 * r
    shoulders = head_y + 1.35 * r
    half = height * (0.17 if look.is_child else 0.135)
    clothes = "#2d2a33" if gown else dress or look.clothes
    _hair_behind(pen, x, head_y, r, look)
    for side in (-1, 1):  # legs and shoes
        pen.box(x + side * half * 0.42 - half * 0.27, ground - height * 0.4, x + side * half * 0.42 + half * 0.27,
                ground - 4, "#4a4550", radius=half * 0.2)  # fmt: skip
        pen.oval(x + side * half * 0.5, ground - 5, half * 0.36, 8, INK)
        pen.box(x + side * half - half * 0.24, shoulders + height * 0.02, x + side * half + half * 0.24,
                ground - height * 0.38, _mix(clothes, INK, 0.14), radius=half * 0.24)  # fmt: skip
        pen.oval(x + side * half, ground - height * 0.375, half * 0.19, half * 0.2, look.skin)
    pen.box(x - half, shoulders, x + half, ground - height * (0.3 if not (gown or dress) else 0.5), clothes,
            radius=half * 0.55)  # fmt: skip
    if gown or dress:  # it opens towards the ground
        pen.shape(
            [(x - half * 0.8, shoulders + half), (x + half * 0.8, shoulders + half),
             (x + half * 1.45, ground - height * 0.1), (x - half * 1.45, ground - height * 0.1)],
            clothes,
        )  # fmt: skip
    pen.box(x - r * 0.33, head_y + r * 0.6, x + r * 0.33, shoulders + r * 0.35, _mix(look.skin, "#7a3b22", 0.22),
            radius=r * 0.3)  # fmt: skip
    _head(pen, x, head_y, r, look)
    if gown:
        pen.shape([(x - 1.35 * r, head_y - 0.95 * r), (x, head_y - 1.4 * r), (x + 1.35 * r, head_y - 0.95 * r),
                   (x, head_y - 0.5 * r)], "#2d2a33")  # fmt: skip
        pen.line([(x, head_y - 0.95 * r), (x + 1.05 * r, head_y - 0.8 * r), (x + 1.05 * r, head_y)], "#d9a441", r * 0.09)


def _group(pen: _Pen, looks, ground, height, middle=600, **extra):
    """Everybody side by side, children in front."""
    step = min(210, 900 / max(1, len(looks)))
    start = middle - step * (len(looks) - 1) / 2
    for index, look in sorted(enumerate(looks), key=lambda pair: pair[1].is_child):
        tall = height * (0.62 if look.is_child else 0.96 + 0.04 * (index % 3))
        _person(pen, start + index * step, ground + (18 if look.is_child else 0), tall, look, **extra)


def _bunting(pen: _Pen, y, colours, drop=70):
    points = [(x, y + drop * (1 - ((x % 400) / 200 - 1) ** 2)) for x in range(0, 1201, 20)]
    pen.line(points, "#6a625a", 3)
    for index, (x, top) in enumerate(points[1::3]):
        pen.shape([(x - 20, top), (x + 20, top), (x + 20, top + 50), (x, top + 34), (x - 20, top + 50)],
                  colours[index % len(colours)])  # fmt: skip


def _beach(pen, looks):
    pen.oval(980, 150, 70, 70, "#f8d98a")
    pen.box(0, 360, 1200, 560, "#5fa3ad")
    for x, y in ((120, 410), (520, 440), (900, 400), (330, 480), (1050, 470)):
        pen.line([(x, y), (x + 90, y)], "#b9dcdb", 6)
    pen.oval(600, 1080, 1100, 570, "#efd9ab")
    pen.box(158, 330, 170, 660, "#8a6a4a")
    pen.draw.pieslice(pen._big((14, 230, 314, 470)), 180, 360, fill="#c8553d")
    pen.draw.pieslice(pen._big((114, 230, 214, 470)), 180, 360, fill="#f6efe0")
    _group(pen, looks, 710, 400, middle=690)


def _june_party(pen, looks):
    for x, y in ((90, 60), (300, 30), (700, 50), (1000, 90), (1130, 40), (480, 100)):
        pen.oval(x, y, 4, 4, "#f7e7b4")
    pen.oval(250, 900, 700, 330, "#54633f")
    pen.oval(950, 900, 700, 300, "#465636")
    colours = ("#d9a441", "#c8553d", "#6f8f5f", "#5b9aa8", "#e9d8b4")
    _bunting(pen, 60, colours)
    _bunting(pen, 160, colours[2:] + colours[:2], 60)
    for dx, height, colour in ((0, 190, "#e0752d"), (0, 125, "#f2b441"), (0, 65, "#fbe6a4")):
        pen.shape([(1050 - height * 0.38, 690), (1050 + dx, 690 - height), (1050 + height * 0.38, 690)], colour)
    pen.line([(980, 700), (1120, 676)], "#5b3b26", 20)
    pen.line([(980, 676), (1120, 700)], "#6d4830", 20)
    _group(pen, looks, 715, 410, middle=510)


def _forge(pen, looks):
    pen.box(0, 640, 1200, 800, "#8c7a66")
    pen.box(800, 60, 1120, 660, "#8f6a55")
    for row in range(8):
        for column in range(4):
            left = 806 + column * 80 - (row % 2) * 30
            pen.box(max(804, left), 70 + row * 72, min(1116, left + 70), 132 + row * 72, "#a67d65", radius=5)
    pen.draw.pieslice(pen._big((860, 330, 1060, 700)), 180, 360, fill="#3a2a22")
    pen.oval(960, 512, 66, 40, "#e0752d")
    pen.oval(960, 520, 40, 24, "#f7d27a")
    for x in (90, 160, 230):
        pen.line([(x, 130), (x, 260)], "#4d3d31", 12)
        pen.box(x - 32, 245, x + 32, 290, "#5f6266", radius=6)
    pen.box(50, 116, 280, 132, "#6d4830")
    _group(pen, looks, 720, 450, middle=430)
    pen.box(610, 640, 700, 735, "#6d4830", radius=8)
    pen.shape([(560, 585), (760, 585), (730, 622), (690, 645), (620, 645), (600, 622)], "#4b4e53")


def _christmas(pen, looks):
    pen.box(0, 650, 1200, 800, "#b98d63")
    pen.box(110, 110, 390, 420, "#f6efe0", radius=10)
    pen.box(128, 128, 372, 402, "#2f4a63", radius=6)
    pen.line([(250, 128), (250, 402)], "#f6efe0", 10)
    pen.line([(128, 265), (372, 265)], "#f6efe0", 10)
    for x, y in ((170, 170), (300, 200), (210, 320), (330, 340), (280, 150)):
        pen.oval(x, y, 5, 5, "#ffffff")
    pen.box(995, 620, 1035, 700, "#6d4830")
    for top, bottom, half in ((150, 350, 95), (260, 500, 135), (390, 650, 175)):
        pen.shape([(1015, top), (1015 + half, bottom), (1015 - half, bottom)], "#3f6a43")
    for x, y, colour in ((1000, 300, "#d9a441"), (1050, 340, "#c8553d"), (960, 440, "#c8553d"), (1070, 470, "#e9d8b4"),
                         (1010, 520, "#d9a441"), (920, 600, "#e9d8b4"), (1110, 600, "#c8553d")):  # fmt: skip
        pen.oval(x, y, 13, 13, colour)
    pen.oval(1015, 145, 20, 20, "#f2c14e")
    pen.box(860, 670, 950, 740, "#c8553d", radius=6)
    pen.box(898, 670, 912, 740, "#f2c14e")
    _group(pen, looks, 725, 420, middle=480)


def _graduation(pen, looks):
    for x in (90, 330, 570, 810, 1050):
        pen.box(x - 26, 120, x + 86, 620, "#efe6d6")
        pen.box(x - 42, 100, x + 102, 136, "#e0d3bd")
    pen.box(0, 60, 1200, 104, "#e0d3bd")
    pen.box(0, 610, 1200, 800, "#a9b98f")
    colours = ("#c8553d", "#d9a441", "#2f5d73", "#f6efe0", "#6f8f5f")
    for index in range(46):
        x, y = (index * 509 + index * index * 31) % 1200, (index * 211 + index * index * 17) % 330
        pen.box(x, y, x + 13, y + 9, colours[index % 5], radius=2)
    step, start = 200, 600 - 100 * (len(looks) - 1)
    for index, look in enumerate(looks):
        _person(pen, start + index * step, 725, 440, look, gown=index == 0)


def _birthday(pen, looks):
    colours = ("#c8553d", "#d9a441", "#6f8f5f", "#5b9aa8", "#7b4b66")
    _bunting(pen, 36, colours)
    for x, y, colour in ((110, 270, "#c8553d"), (190, 220, "#d9a441"), (1010, 220, "#5b9aa8"), (1095, 280, "#c8553d")):
        pen.line([(x, y), (x + 10, 640)], "#a89a88", 3)
        pen.oval(x, y, 46, 56, colour)
        pen.oval(x - 15, y - 20, 9, 13, _mix(colour, "#ffffff", 0.45))
    adults = [look for look in looks if not look.is_child]
    children = [look for look in looks if look.is_child]
    _group(pen, adults, 760, 500)
    for look in children:
        _person(pen, 500, 760, 370, look)
    pen.box(180, 640, 1020, 800, "#f6efe0", radius=14)
    pen.box(180, 640, 1020, 664, "#e3d5bc", radius=10)
    _cake(pen, 690, 642, 0.62)
    pen.line([(690, 540), (690, 500)], "#f6efe0", 9)
    pen.oval(690, 490, 8, 13, "#f2b441")


def _wedding(pen, looks):
    pen.box(330, 130, 870, 660, "#f6ecdb")
    pen.shape([(300, 140), (600, 10), (900, 140)], "#a5573e")
    pen.draw.pieslice(pen._big((480, 250, 720, 620)), 180, 360, fill="#7a5138")
    pen.box(480, 430, 720, 660, "#7a5138")
    pen.oval(600, 190, 34, 34, "#8fb0bb")
    pen.oval(150, 560, 170, 210, "#6f8f5f")
    pen.oval(1060, 550, 180, 230, "#5f7f52")
    pen.box(0, 650, 1200, 800, "#c9b996")
    step, start = 215, 600 - 107 * (len(looks) - 1)
    for index, look in enumerate(looks):
        _person(pen, start + index * step, 735, 450, look, dress="#fdfaf3" if index == 1 else None)
    pen.oval(start + step, 545, 26, 22, "#c8553d")
    pen.oval(start + step - 22, 556, 17, 16, "#ead3cf")
    pen.oval(start + step + 22, 556, 17, 16, "#d9a441")


def _cake(pen, x, ground, size):
    half = 170 * size
    pen.oval(x, ground - 6, half * 1.3, 26 * size, "#d8cbb4")
    pen.box(x - half, ground - 165 * size, x + half, ground - 8 * size, "#e2ab4d", radius=26 * size)
    pen.box(x - half, ground - 165 * size, x + half, ground - 110 * size, "#c98634", radius=26 * size)


def _table(pen):
    pen.box(0, 520, 1200, 800, "#b98d63")
    pen.box(0, 520, 1200, 536, "#a57a52")
    for row in range(0, 520, 130):
        for column in range(0, 1200, 130):
            pen.box(column + 4, row + 4, column + 126, row + 126, "#e4ebdd" if (row + column) // 130 % 2 else "#dbe5d6", 6)


def _corn_cake(pen, looks):
    _table(pen)
    pen.oval(560, 690, 330, 62, "#fbf7ee")
    _cake(pen, 560, 680, 1.35)
    pen.shape([(850, 700), (1090, 700), (1090, 610)], "#e2ab4d")
    pen.shape([(850, 700), (1090, 610), (1090, 590), (850, 680)], "#c98634")
    pen.oval(980, 712, 170, 24, "#fbf7ee")
    pen.shape([(850, 704), (1090, 704), (1090, 610)], "#f0c56b")
    for x in (430, 510, 590, 670):
        pen.oval(x, 486, 9, 6, "#fbf1d8")


def _baked_rice(pen, looks):
    _table(pen)
    pen.oval(600, 640, 420, 120, "#c8553d")
    pen.oval(600, 610, 410, 112, "#a8412d")
    pen.oval(600, 604, 378, 96, "#f0c56b")
    for index in range(70):
        x, y = 600 + ((index * 137) % 640 - 320), 604 + ((index * 53) % 130 - 65)
        if ((x - 600) / 350) ** 2 + ((y - 604) / 82) ** 2 < 1:
            pen.oval(x, y, 9 + index % 14, 5 + index % 7, ("#fbe9b8", "#d98f35", "#6f8f5f", "#fff6dc")[index % 4])
    for side in (-1, 1):
        pen.oval(600 + side * 430, 612, 36, 22, "#a8412d")


def _cheese_bread(pen, looks):
    _table(pen)
    pen.oval(600, 700, 400, 54, "#8a5f3c")
    for y, xs in ((650, (330, 465, 600, 735, 870)), (570, (400, 533, 667, 800)), (495, (470, 600, 730))):
        for x in xs:
            pen.oval(x, y, 78, 62, "#d99a45")
            pen.oval(x - 6, y - 8, 66, 48, "#f0c878")
            pen.oval(x - 20, y - 24, 16, 9, "#fae6b4")
    pen.shape([(200, 640), (1000, 640), (930, 760), (270, 760)], "#a87648")
    for x in range(260, 960, 60):
        pen.line([(x, 646), (x + 20, 752)], "#8a5f3c", 6)
    pen.line([(222, 680), (980, 680)], "#c49463", 8)
    pen.line([(245, 720), (958, 720)], "#c49463", 8)


def _hills(pen, looks):
    pen.oval(930, 180, 66, 66, "#f8d98a")
    pen.oval(250, 900, 700, 440, "#8fa878")
    pen.oval(950, 900, 700, 400, "#6f8f5f")
    _group(pen, looks, 700, 410)


# The name of the picture in demo/family.toml, its sky or wall, and who draws it.
SCENES = {
    "casamento-anselmo-dalva": ("#dfe7e3", _wedding),
    "domingo-na-praia": ("#cfe3e6", _beach),
    "festa-junina": ("#27354a", _june_party),
    "oficina-do-ferreiro": ("#cdbba4", _forge),
    "natal-em-curitiba": ("#ecd9bd", _christmas),
    "formatura-da-lia": ("#cfdde2", _graduation),
    "primeiro-aniversario-do-theo": ("#f3e3cd", _birthday),
    "bolo-de-fuba-da-dalva": ("#f6f1e7", _corn_cake),
    "arroz-de-forno-da-cecilia": ("#f6f1e7", _baked_rice),
    "pao-de-queijo-da-olga": ("#f6f1e7", _cheese_bread),
}


@lru_cache(maxsize=32)
def scene(name: str, looks: tuple[Look, ...] = (), old: bool = False) -> bytes:
    """A "photo", 1200 x 800. A name without a drawing of its own gets hills."""
    background, draw = SCENES.get(name, ("#d6e4e6", _hills))
    pen = _Pen(1200, 800, background)
    draw(pen, looks)
    return pen.png(old=old)
