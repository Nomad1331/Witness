"""Render docs/demo.gif from real Witness CLI output.

This optional media tool needs Pillow and a monospaced font; neither is a
runtime dependency of Witness. Usage:

    python tools/make_demo_gif.py
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "demo.gif"
W, H = 960, 620

BG_TOP = (7, 15, 28)
BG_BOTTOM = (13, 23, 42)
PANEL = (15, 26, 45)
BORDER = (31, 46, 68)
TEXT = (228, 235, 245)
MUTED = (139, 155, 178)
GOLD = (250, 204, 92)
GREEN = (76, 222, 169)
RED = (251, 146, 112)
BLUE = (94, 198, 238)


@dataclass(frozen=True)
class Case:
    title: str
    patterns: tuple[str, str]
    flags: tuple[str, ...] = ()
    lines: tuple[str, ...] = ()
    exit_code: int = 0


CASES = (
    Case("THE PLAUSIBLE REFACTOR", ("([a-z]+-?)+", "[a-z]+(?:-[a-z]+)*")),
    Case("THE REPAIR", ("(?:[a-z]+-)*[a-z]+", "[a-z]+(?:-[a-z]+)*")),
    Case("NOT JUST VISIBLE TEXT", ("a\\*", "a.")),
    Case("SCOPE IT TO REAL INPUTS", ("a\\*", "a."), flags=("--printable",)),
    Case("WHAT THE MIGRATION CHANGED", ("[a-z]{2,5}", "[a-z]{3,6}"), flags=("--directions",)),
    Case("IT KNOWS WHEN TO STOP", ("(a|b)*a[ab]{15}", "(a|b)*a[ab]{16}")),
)


def _font_path(name: str) -> str | None:
    windows = Path("C:/Windows/Fonts")
    candidates = [windows / name]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    for name in ("DejaVuSansMono.ttf", "LiberationMono-Regular.ttf"):
        found = shutil.which(name)
        if found:
            return found
    return None


NORMAL = _font_path("consola.ttf")
BOLD = _font_path("consolab.ttf") or NORMAL
if NORMAL is None:
    raise SystemExit("No monospaced font found; install Consolas or DejaVu Sans Mono")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD if bold else NORMAL, size)


F_LABEL = font(15, True)
F_SMALL = font(15)
F_CMD = font(18)
F_OUT = font(20)
F_VERDICT = font(30, True)
F_TITLE = font(72, True)
F_TAG = font(26)
F_MID = font(22)


def gradient() -> Image.Image:
    image = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(image)
    for y in range(H):
        ratio = y / max(1, H - 1)
        colour = tuple(round(BG_TOP[i] * (1 - ratio) + BG_BOTTOM[i] * ratio) for i in range(3))
        draw.line((0, y, W, y), fill=colour)
    return image


def draw_wrapped(draw: ImageDraw.ImageDraw, xy, text, fnt, fill, width, spacing=8):
    x, y = xy
    words = text.split()
    line = ""
    for word in words:
        candidate = (line + " " + word).strip()
        if draw.textlength(candidate, font=fnt) <= width:
            line = candidate
        else:
            draw.text((x, y), line, font=fnt, fill=fill)
            y += fnt.size + spacing
            line = word
    if line:
        draw.text((x, y), line, font=fnt, fill=fill)
        y += fnt.size + spacing
    return y


def title_card() -> Image.Image:
    image = gradient()
    draw = ImageDraw.Draw(image)
    draw.text((70, 112), "WITNESS", font=F_TITLE, fill=TEXT)
    draw.text((74, 214), "validator migration safety report", font=F_TAG, fill=GOLD)
    draw_wrapped(
        draw,
        (74, 276),
        "Prove two regexes accept the same byte strings, or get the shortest input that breaks them.",
        F_MID,
        MUTED,
        760,
        spacing=10,
    )
    draw.line((74, 430, 886, 430), fill=BORDER, width=2)
    draw.text((74, 450), "Code Olympics Winter 2026  /  Precision", font=F_SMALL, fill=MUTED)
    draw.text((690, 450), "Python  /  stdlib only", font=F_SMALL, fill=MUTED)
    return image


def base_terminal(index: int) -> Image.Image:
    image = gradient()
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, W, 58), fill=PANEL)
    draw.line((0, 58, W, 58), fill=BORDER, width=2)
    draw.text((34, 18), "WITNESS", font=font(20, True), fill=GOLD)
    draw.text((150, 21), "validator migration safety report", font=F_SMALL, fill=MUTED)
    draw.text((690, 21), "Code Olympics Winter 2026", font=F_SMALL, fill=MUTED)
    draw.text(
        (44, 82),
        f"CASE {index + 1:02d} / {len(CASES):02d}   {CASES[index].title}",
        font=F_LABEL,
        fill=GOLD,
    )
    # Four slim case progress marks.
    for mark in range(len(CASES)):
        x0 = 44 + mark * 52
        colour = GOLD if mark == index else BORDER
        draw.rounded_rectangle((x0, H - 30, x0 + 38, H - 24), radius=3, fill=colour)
    return image


def command_text(patterns: tuple[str, str], flags: tuple[str, ...] = ()) -> str:
    # These four display patterns contain no double quote, dollar, backtick
    # or percent sign, so double-quoted args are literal in bash, zsh,
    # PowerShell and cmd.exe. Do not use repr(): it doubles backslashes and
    # makes the displayed command disagree with the actual invocation.
    for pattern in patterns:
        if any(char in pattern for char in ('"', "$", "`", "%")):
            raise ValueError("display pattern needs a shell-specific quoting rule")
    return " ".join(("python", "-m", "witness", *flags, *(f'"{pattern}"' for pattern in patterns)))


def output_colour(line: str) -> tuple[int, int, int]:
    if line == "DIFFERENT":
        return GOLD
    if line == "EQUIVALENT":
        return GREEN
    if line == "UNDECIDED":
        return RED
    if line.startswith(("Shortest witness", "Hex", "Accepted by", "No equivalence", "Reason")):
        return TEXT
    return MUTED


def terminal_card(index: int, typed_chars: int, shown_lines: int) -> Image.Image:
    image = base_terminal(index)
    draw = ImageDraw.Draw(image)
    command = command_text(CASES[index].patterns, CASES[index].flags)
    prompt = "$ "
    draw.text((44, 132), prompt, font=F_CMD, fill=BLUE)
    visible = command[:typed_chars]
    draw.text((70, 132), visible, font=F_CMD, fill=TEXT)
    if typed_chars < len(command):
        cursor_x = 70 + draw.textlength(visible, font=F_CMD) + 2
        draw.rectangle((cursor_x, 133, cursor_x + 10, 156), fill=BLUE)
    else:
        cursor_x = 70 + draw.textlength(visible, font=F_CMD) + 4
        draw.rectangle((cursor_x, 133, cursor_x + 10, 156), fill=MUTED)
    if shown_lines:
        y = 187
        for raw_line in CASES[index].lines[:shown_lines]:
            colour = output_colour(raw_line)
            use_font = F_VERDICT if raw_line in ("DIFFERENT", "EQUIVALENT", "UNDECIDED") else F_OUT
            draw.text((48, y), raw_line, font=use_font, fill=colour)
            y += 46 if raw_line in ("DIFFERENT", "EQUIVALENT", "UNDECIDED") else 31
    return image


def outro_card(result_rows: list[str]) -> Image.Image:
    image = gradient()
    draw = ImageDraw.Draw(image)
    draw.text((70, 102), "Shortest witness.", font=F_TITLE, fill=TEXT)
    draw.text((74, 204), "Or a proof that none exists.", font=F_TAG, fill=GOLD)
    y = 286
    for text, colour in result_rows:
        draw.text((74, y), text, font=F_MID, fill=colour)
        y += 38
    draw.line((74, 470, 886, 470), fill=BORDER, width=2)
    draw.text((74, 489), "github.com/Nomad1331/witness", font=F_MID, fill=BLUE)
    return image


def collect_real_outputs() -> list[Case]:
    collected: list[Case] = []
    for case in CASES:
        completed = subprocess.run(
            [sys.executable, "-m", "witness", *case.flags, *case.patterns],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if completed.returncode not in (0, 1, 3):
            raise SystemExit(
                f"unexpected exit for {case.patterns}: {completed.returncode}\n{completed.stderr}"
            )
        lines = tuple(completed.stdout.strip("\n").splitlines())
        collected.append(
            Case(
                case.title,
                case.patterns,
                flags=case.flags,
                lines=lines,
                exit_code=completed.returncode,
            )
        )
    return collected


def main() -> int:
    global CASES
    CASES = collect_real_outputs()
    # Verify the animation shows what the commands really return.
    for case in CASES:
        assert case.lines[0] in {"DIFFERENT", "EQUIVALENT", "UNDECIDED"}

    frames: list[Image.Image] = []
    durations: list[int] = []

    def add(image: Image.Image, ms: int) -> None:
        frames.append(image.copy())
        durations.append(ms)

    add(title_card(), 2200)
    for index, case in enumerate(CASES):
        command = command_text(case.patterns, case.flags)
        step = max(1, len(command) // 18)
        for chars in range(0, len(command) + 1, step):
            add(terminal_card(index, chars, 0), 28)
        add(terminal_card(index, len(command), 0), 480)
        for shown in range(1, len(case.lines) + 1):
            add(terminal_card(index, len(command), shown), 500 if shown == 1 else 180)
        add(terminal_card(index, len(command), len(case.lines)), 2300)

    add(
        outro_card(
            [
                ("DIFFERENT  ->  shortest witness", GOLD),
                ("EQUIVALENT  ->  exhausted proof", GREEN),
                ("UNDECIDED  ->  honest refusal", RED),
            ]
        ),
        3000,
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        OUTPUT,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )
    with Image.open(OUTPUT) as saved:
        saved_frames = saved.n_frames
        saved_ms = 0
        for frame_index in range(saved_frames):
            saved.seek(frame_index)
            saved_ms += saved.info.get("duration", 0)
    print(
        f"Wrote {OUTPUT} ({saved_frames} GIF frames, {saved_ms / 1000:.2f}s, "
        f"{OUTPUT.stat().st_size:,} bytes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
