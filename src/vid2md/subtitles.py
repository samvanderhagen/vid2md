"""Parse WebVTT / SRT into clean, de-duplicated cues."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

_TS = re.compile(
    r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
)
_TAG = re.compile(r"<[^>]+>")
_BRACKET_NOISE = re.compile(r"\[(?:music|música|applause|aplausos|laughter|risos)\]", re.I)


@dataclass
class Cue:
    start: float
    end: float
    text: str


def _secs(h, m, s, ms) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse(text: str) -> list[Cue]:
    """Parse VTT or SRT. Handles YouTube auto-captions, whose cues repeat the previous line."""
    cues: list[Cue] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    for block in blocks:
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = _TS.search(line)
            if not m:
                continue
            g = m.groups()
            start, end = _secs(*g[0:4]), _secs(*g[4:8])
            body = []
            for raw in lines[i + 1 :]:
                t = html.unescape(_TAG.sub("", raw)).strip()
                t = _BRACKET_NOISE.sub("", t).strip()
                if t:
                    body.append(t)
            if body:
                cues.append(Cue(start, end, "\n".join(body)))
            break
    return _dedupe_rolling(cues)


def _dedupe_rolling(cues: list[Cue]) -> list[Cue]:
    """Drop lines already emitted by the previous cue (rolling auto-captions)."""
    out: list[Cue] = []
    recent: list[str] = []
    for c in cues:
        new_lines = [ln for ln in c.text.split("\n") if ln not in recent]
        recent = (recent + c.text.split("\n"))[-4:]
        if new_lines:
            out.append(Cue(c.start, c.end, " ".join(new_lines)))
    return out


def merge_paragraphs(cues: list[Cue], seconds: float = 45.0, breaks: list[float] | None = None) -> list[Cue]:
    """Group cues into paragraphs of roughly `seconds`, breaking at sentence ends when possible
    and always at the given `breaks` (e.g. chapter starts)."""
    paras: list[Cue] = []
    cur: list[str] = []
    start = end = 0.0
    pending = sorted(b for b in (breaks or []) if b > 0)
    for c in cues:
        if pending and c.start >= pending[0] - 0.5:
            while pending and c.start >= pending[0] - 0.5:
                pending.pop(0)
            if cur:
                paras.append(Cue(start, end, " ".join(cur)))
                cur = []
        if not cur:
            start = c.start
        cur.append(c.text)
        end = c.end
        long_enough = end - start >= seconds
        if long_enough and (c.text.rstrip().endswith((".", "?", "!")) or end - start >= seconds * 1.6):
            paras.append(Cue(start, end, " ".join(cur)))
            cur = []
    if cur:
        paras.append(Cue(start, end, " ".join(cur)))
    return paras
