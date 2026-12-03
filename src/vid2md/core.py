"""Orchestrate: metadata + transcript + optional on-screen text -> Markdown."""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import frames as fr
from . import sources as src
from .subtitles import Cue, merge_paragraphs


@dataclass
class Options:
    frames: bool = False            # OCR on-screen text (needs the video file; downloads it for URLs)
    lang: str | None = None         # preferred transcript language, e.g. "pt" or "en"
    ocr_lang: str = "eng+por"       # tesseract language models
    whisper: bool = True            # fall back to local Whisper when no captions exist
    whisper_model: str = "small"
    paragraph_seconds: float = 45.0
    scene: float = 0.3              # ffmpeg scene-change threshold (lower = more frames)
    max_gap: float = 20.0           # also sample a frame at least every N seconds
    keep_frames: str | None = None  # copy de-duplicated keyframes here (so an LLM can view only the ones it needs)
    description: bool = False       # include the video description
    cookies_from_browser: str | None = None  # e.g. "firefox": reuse browser login if YouTube blocks
    cookies: str | None = None      # Netscape cookies.txt file


def ts(sec: float) -> str:
    sec = int(sec)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def convert(source: str, opt: Options | None = None) -> str:
    opt = opt or Options()
    notes: list[str] = []
    with tempfile.TemporaryDirectory(prefix="vid2md-") as tmp:
        work = Path(tmp)
        media: Path | None = None
        captions: tuple[list[Cue], str] | None = None

        if src.is_url(source):
            auth = src.auth_opts(opt.cookies_from_browser, opt.cookies)
            info = src.url_info(source, auth)
            meta = src.meta_from_info(info, source)
            captions = src.url_captions(info, opt.lang, auth)
            need_audio = captions is None and opt.whisper and src.whisper_available()
            if opt.frames or need_audio:
                media = src.download_video(source, work, need_video=opt.frames, need_audio=need_audio,
                                           auth=auth)
        else:
            media = Path(source).expanduser().resolve()
            if not media.exists():
                raise FileNotFoundError(source)
            probe = src.ffprobe(media)
            meta = src.local_meta(media, probe)
            captions = src.local_captions(media, probe, opt.lang)

        if captions is None:
            if opt.whisper and src.whisper_available() and media is not None:
                captions = src.whisper_transcribe(media, work, opt.whisper_model, opt.lang)
            elif opt.whisper and not src.whisper_available():
                notes.append("No captions found and local Whisper is not installed "
                             "(`pip install 'vid2md[whisper]'`).")
            else:
                notes.append("No captions found.")

        shots: list[fr.Shot] = []
        if opt.frames and media is not None:
            lang = fr.resolve_ocr_lang(opt.ocr_lang)
            if lang is None:
                notes.append("Tesseract not installed: on-screen text skipped.")
            else:
                if lang != opt.ocr_lang:
                    notes.append(f"OCR language '{opt.ocr_lang}' not installed; used '{lang}'.")
                shots = fr.on_screen_text(media, work, lang, opt.scene, opt.max_gap)
                if opt.keep_frames:
                    dest = Path(opt.keep_frames).expanduser().resolve()
                    dest.mkdir(parents=True, exist_ok=True)
                    for s in shots:
                        new = dest / f"{ts(s.t).replace(':', '-')}.jpg"
                        i = 2
                        while new.exists():
                            new = dest / f"{ts(s.t).replace(':', '-')}_{i}.jpg"
                            i += 1
                        shutil.copy(s.image, new)
                        s.image = new
                    keep = True
                else:
                    keep = False
        else:
            keep = False

        return render(meta, captions, shots, notes, opt, keep)


def render(meta: src.Meta, captions, shots, notes, opt: Options, keep_frames: bool) -> str:
    out = [f"# {meta.title or 'Video'}", ""]
    facts = [f"- Source: {meta.source}"]
    if meta.uploader:
        facts.append(f"- Channel: {meta.uploader}")
    if meta.duration:
        facts.append(f"- Duration: {ts(meta.duration)}")
    if captions:
        facts.append(f"- Transcript: {captions[1]}")
    if opt.frames:
        facts.append(f"- On-screen text: {len(shots)} unique frames (local OCR, may contain errors)")
    out += facts + [""]
    for n in notes:
        out.append(f"> Note: {n}")
    if notes:
        out.append("")

    if opt.description and meta.description:
        out += ["## Description", "", meta.description.strip(), ""]

    chapters = meta.chapters or []
    if chapters:
        out += ["## Chapters", ""]
        out += [f"- [{ts(c.get('start_time', 0))}] {c.get('title', '')}" for c in chapters]
        out.append("")

    # Interleave transcript paragraphs and on-screen text in time order.
    events: list[tuple[float, int, str]] = []
    if captions:
        for p in merge_paragraphs(captions[0], opt.paragraph_seconds,
                                  [c.get("start_time", 0) for c in chapters]):
            events.append((p.start, 1, f"**[{ts(p.start)}]** {p.text}"))
    for s in shots:
        body = "\n".join(f"> {ln}" for ln in s.text.splitlines())
        img = f" `{s.image}`" if keep_frames else ""
        events.append((s.t, 0, f"> 🖼 **On screen [{ts(s.t)}]**{img}\n{body}"))
    for c in chapters:
        events.append((c.get("start_time", 0), -1, f"### {c.get('title', '')}"))
    events.sort(key=lambda e: (e[0], e[1]))

    if events:
        out += ["## Content", ""]
        for _, _, text in events:
            out += [text, ""]
    return "\n".join(out).rstrip() + "\n"
