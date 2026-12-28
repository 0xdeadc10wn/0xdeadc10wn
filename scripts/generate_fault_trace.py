#!/usr/bin/env python3
"""Generate the small terminal-style fault trace GIF used in the profile README.

Requires: Pillow (python -m pip install Pillow)
Run from the repository root: python scripts/generate_fault_trace.py
"""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 980, 190
FRAME_COUNT = 12
FRAME_DURATION_MS = 175

BG = (10, 12, 15)
PANEL = (15, 18, 22)
BAR = (21, 24, 29)
BORDER = (61, 65, 73)
WHITE = (222, 224, 229)
MUTED = (145, 150, 159)
DIM = (87, 93, 103)
BRIGHT = (241, 242, 244)

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
)


def load_font(size: int):
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


FONTS = {
    "tiny": load_font(9),
    "small": load_font(11),
    "body": load_font(13),
    "bold": ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 13
    ) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf").exists()
    else load_font(13),
    "big": ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 20
    ) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf").exists()
    else load_font(20),
}


def draw_frame(frame_index: int) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (1, 1, WIDTH - 2, HEIGHT - 2), radius=5, fill=PANEL, outline=BORDER
    )
    draw.rounded_rectangle((2, 2, WIDTH - 3, 25), radius=4, fill=BAR)
    draw.rectangle((2, 19, WIDTH - 3, 25), fill=BAR)

    for index, x in enumerate((16, 29, 42)):
        shade = 95 + index * 13
        draw.ellipse((x - 3, 10, x + 3, 16), fill=(shade, shade + 4, shade + 12))

    draw.text((60, 7), r"F:\TRACE\CRASH_DUMP.LOG", font=FONTS["tiny"], fill=MUTED)
    draw.text(
        (WIDTH - 18, 7), "READ ONLY  //  PID 0x07F3",
        font=FONTS["tiny"], fill=MUTED, anchor="ra"
    )

    draw.line((20, 37, WIDTH - 20, 37), fill=(43, 47, 54), width=1)
    draw.text((22, 45), "FAULT TRACE / SYNTHETIC SESSION", font=FONTS["tiny"], fill=DIM)
    draw.text(
        (WIDTH - 22, 45), "x86-64  ::  EXCEPTION VIEW",
        font=FONTS["tiny"], fill=DIM, anchor="ra"
    )
    draw.line((646, 58, 646, 154), fill=(48, 52, 60), width=1)

    lines = (
        ("PS C:\\lab\\trace> inspect --last-fault", WHITE),
        ("[00.001] process memory mapped .............. OK", MUTED),
        ("[00.014] exception raised ................... 0xC0000005", WHITE),
        ("[00.015] access violation ................... CONFIRMED", MUTED),
        ("[00.021] root cause .......................... UNDER REVIEW", MUTED),
    )
    y = 62
    for index, (line, color) in enumerate(lines):
        x_offset = 1 if frame_index in (7, 8) and index == 2 else 0
        draw.text((25 + x_offset, y), line, font=FONTS["body"], fill=color)
        y += 18

    if (frame_index // 3) % 2 == 0:
        draw.rectangle((25, 155, 34, 168), fill=WHITE)
    else:
        draw.text((25, 153), "_", font=FONTS["body"], fill=WHITE)
    draw.text(
        (44, 155), "waiting for a better explanation...",
        font=FONTS["small"], fill=DIM
    )

    draw.text((668, 63), "EXCEPTION CODE", font=FONTS["tiny"], fill=DIM)
    draw.text((668, 77), "0xC0000005", font=FONTS["big"], fill=BRIGHT)
    draw.text((669, 101), "ACCESS VIOLATION", font=FONTS["small"], fill=MUTED)
    draw.line((668, 119, WIDTH - 24, 119), fill=(47, 51, 58), width=1)
    draw.text(
        (668, 128), "0xC0000374  HEAP CORRUPTION",
        font=FONTS["tiny"], fill=MUTED
    )
    draw.text(
        (668, 143), "0xC0000409  STACK OVERRUN",
        font=FONTS["tiny"], fill=MUTED
    )

    scan_x = 24 + int((WIDTH - 52) * (frame_index / (FRAME_COUNT - 1)))
    draw.line((scan_x, 39, scan_x, HEIGHT - 14), fill=(105, 111, 121), width=1)

    if frame_index in (5, 6, 7):
        tear_y = 84 + (frame_index - 5) * 4
        draw.rectangle((660, tear_y, WIDTH - 23, tear_y + 1), fill=(88, 93, 102))

    draw.line((20, 178, WIDTH - 20, 178), fill=(43, 47, 54), width=1)
    draw.text(
        (22, 181), "TRACE COMPLETE  /  ROOT CAUSE PENDING",
        font=FONTS["tiny"], fill=DIM, anchor="lt"
    )
    draw.text(
        (WIDTH - 22, 181), f"FRAME {frame_index + 1:02d}/{FRAME_COUNT:02d}",
        font=FONTS["tiny"], fill=DIM, anchor="rt"
    )
    return image


def main() -> None:
    frames = [draw_frame(index) for index in range(FRAME_COUNT)]
    palette_source = frames[0].quantize(colors=24, method=Image.Quantize.MEDIANCUT)
    shared_palette = Image.new("P", (1, 1))
    shared_palette.putpalette(palette_source.getpalette())
    indexed_frames = [
        frame.quantize(palette=shared_palette, dither=Image.Dither.NONE)
        for frame in frames
    ]

    output = Path("assets/fault-trace.gif")
    output.parent.mkdir(parents=True, exist_ok=True)
    indexed_frames[0].save(
        output,
        save_all=True,
        append_images=indexed_frames[1:],
        duration=FRAME_DURATION_MS,
        loop=0,
        optimize=True,
        disposal=1,
    )
    print(f"Generated {output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
