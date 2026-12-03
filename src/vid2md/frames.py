"""Extract on-screen text with zero LLM tokens: ffmpeg scene-change keyframes + local Tesseract OCR."""

from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path


@dataclass
class Shot:
    t: float
    image: Path
    text: str


def tesseract_langs() -> set[str]:
    if not shutil.which("tesseract"):
        return set()
    out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout
    return {ln.strip() for ln in out.splitlines()[1:] if ln.strip()}


def resolve_ocr_lang(requested: str) -> str | None:
    have = tesseract_langs()
    if not have:
        return None
    want = [x for x in requested.split("+") if x in have]
    if want:
        return "+".join(want)
    # fall back to any installed Latin-script model rather than failing
    usable = sorted(have - {"osd", "equ"})
    return usable[0] if usable else None


def keyframes(video: Path, outdir: Path, scene: float = 0.3, max_gap: float = 20.0,
              width: int = 1280) -> list[tuple[float, Path]]:
    """One frame per scene change, plus at least one every `max_gap` seconds (catches slow slide changes)."""
    outdir.mkdir(parents=True, exist_ok=True)
    sel = f"isnan(prev_selected_t)+gt(scene\\,{scene})+gte(t-prev_selected_t\\,{max_gap})"
    vf = f"select='{sel}',scale='min({width},iw)':-2,showinfo"
    r = subprocess.run(
        ["ffmpeg", "-v", "info", "-y", "-i", str(video), "-an", "-sn", "-vf", vf,
         "-fps_mode", "vfr", "-q:v", "3", str(outdir / "f_%05d.jpg")],
        capture_output=True, text=True,
    )
    times = [float(m) for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    files = sorted(outdir.glob("f_*.jpg"))
    return list(zip(times, files))


def ocr(image: Path, lang: str, min_conf: int = 60) -> str:
    """OCR one image, keeping only confident words, rebuilt into lines."""
    r = subprocess.run(
        ["tesseract", str(image), "stdout", "-l", lang, "--psm", "11", "tsv"],
        capture_output=True, text=True,
    )
    lines: dict[tuple, list[str]] = {}
    for row in csv.DictReader(io.StringIO(r.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            conf = float(row.get("conf") or -1)
        except ValueError:
            continue
        word = (row.get("text") or "").strip()
        if conf < min_conf or not word:
            continue
        key = (int(row["block_num"]), int(row["par_num"]), int(row["line_num"]))
        lines.setdefault(key, []).append(word)
    out = [ln for ln in (" ".join(w) for w in lines.values()) if _looks_like_text(ln)]
    return "\n".join(out)


def _looks_like_text(line: str) -> bool:
    """Reject OCR noise (number grids, textures, stray glyphs): need a real word and mostly letters."""
    chars = [c for c in line if not c.isspace()]
    if not chars:
        return False
    letters = sum(c.isalpha() for c in chars)
    has_word = any(sum(c.isalpha() for c in tok) >= 3 and not re.fullmatch(r"[oO0]+", tok)
                   for tok in line.split())
    return has_word and letters / len(chars) >= 0.5


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def on_screen_text(video: Path, workdir: Path, lang: str, scene: float = 0.3,
                   max_gap: float = 20.0, min_chars: int = 12) -> list[Shot]:
    shots: list[Shot] = []
    seen: list[str] = []
    line_counts: dict[str, int] = {}
    for t, img in keyframes(video, workdir / "frames", scene, max_gap):
        raw = ocr(img, lang)
        # drop persistent UI chrome (menus, headers) already seen in 2+ earlier frames
        lines = []
        for ln in raw.splitlines():
            k = _norm(ln)
            if line_counts.get(k, 0) < 2:
                lines.append(ln)
            line_counts[k] = line_counts.get(k, 0) + 1
        text = "\n".join(lines)
        n = _norm(text)
        if len(n) < min_chars:
            continue
        # skip if this frame's text is (mostly) already captured
        if any(SequenceMatcher(None, n, s).ratio() > 0.8 or n in s for s in seen[-15:]):
            continue
        seen.append(n)
        shots.append(Shot(t, img, text))
    return shots
