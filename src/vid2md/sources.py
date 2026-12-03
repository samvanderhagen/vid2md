"""Get a transcript as cheaply as possible: platform captions > embedded/sidecar subs > local Whisper."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .subtitles import Cue, parse


@dataclass
class Meta:
    title: str = ""
    source: str = ""
    duration: float | None = None
    uploader: str = ""
    language: str | None = None
    description: str = ""
    chapters: list[dict] = field(default_factory=list)


def is_url(s: str) -> bool:
    return s.startswith(("http://", "https://", "www."))


def _log(msg: str) -> None:
    import sys

    print(f"[vid2md] {msg}", file=sys.stderr)


# --------------------------------------------------------------------------- URLs (yt-dlp)


def auth_opts(cookies_from_browser: str | None = None, cookies: str | None = None) -> dict:
    """yt-dlp options to reuse a logged-in browser session (gets past YouTube's bot checks).
    Falls back to the VID2MD_COOKIES_FROM_BROWSER / VID2MD_COOKIES env vars (handy for MCP config)."""
    import os

    browser = cookies_from_browser or os.environ.get("VID2MD_COOKIES_FROM_BROWSER")
    cfile = cookies or os.environ.get("VID2MD_COOKIES")
    opts: dict = {}
    if browser:
        # "firefox", "chrome", "brave", "firefox:profile-name" ...
        name, _, profile = browser.partition(":")
        opts["cookiesfrombrowser"] = (name, profile or None, None, None)
    if cfile:
        opts["cookiefile"] = os.path.expanduser(cfile)
    return opts


_BLOCK_HINTS = ("confirm you", "not a bot", "429", "too many requests", "sign in to confirm")


def _friendly(e: Exception) -> Exception:
    msg = str(e)
    if any(h in msg.lower() for h in _BLOCK_HINTS):
        return RuntimeError(
            "YouTube is blocking automated requests from this IP. Retry with your browser's login: "
            "`--cookies-from-browser firefox` (or chrome/brave), or set VID2MD_COOKIES_FROM_BROWSER. "
            f"Original error: {msg.strip()[:300]}"
        )
    return e


def _ydl(extra: dict | None = None):
    import yt_dlp

    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "skip_download": True}
    opts.update(extra or {})
    return yt_dlp.YoutubeDL(opts)


def url_info(url: str, auth: dict | None = None) -> dict:
    try:
        with _ydl(auth) as ydl:
            return ydl.sanitize_info(ydl.extract_info(url, download=False))
    except Exception as e:
        raise _friendly(e) from e


def meta_from_info(info: dict, url: str) -> Meta:
    return Meta(
        title=info.get("title") or "",
        source=info.get("webpage_url") or url,
        duration=info.get("duration"),
        uploader=info.get("uploader") or info.get("channel") or "",
        language=info.get("language"),
        description=info.get("description") or "",
        chapters=info.get("chapters") or [],
    )


def _pick_track(info: dict, lang: str | None) -> tuple[str, str, dict] | None:
    """Return (kind, lang_key, track_entry). Prefers human subs, then original-language auto captions."""
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    manual = {k: v for k, v in manual.items() if k != "live_chat"}
    wanted = [x for x in [lang, info.get("language"), "en", "pt", "pt-BR"] if x]

    def match(tracks: dict, prefixes: list[str]) -> str | None:
        for p in prefixes:
            for k in tracks:
                if k == p or k.split("-")[0] == p.split("-")[0]:
                    return k
        return None

    key = match(manual, wanted)
    if key:
        return "manual", key, _best_fmt(manual[key])
    # auto captions: "<lang>-orig" is the original ASR track; others are machine translations
    orig = [k for k in auto if k.endswith("-orig")]
    key = match({k: 1 for k in orig}, [w + "-orig" for w in wanted]) or (orig[0] if orig else None)
    if lang and not key:
        key = match(auto, [lang])
    if not key:
        key = match(auto, wanted)
    if key:
        return "auto", key, _best_fmt(auto[key])
    if manual:
        k = next(iter(manual))
        return "manual", k, _best_fmt(manual[k])
    return None


def _best_fmt(entries: list[dict]) -> dict:
    for ext in ("vtt", "srt"):
        for e in entries:
            if e.get("ext") == ext:
                return e
    return entries[0]


def url_captions(info: dict, lang: str | None, auth: dict | None = None) -> tuple[list[Cue], str] | None:
    pick = _pick_track(info, lang)
    if not pick:
        return None
    kind, key, entry = pick
    if entry.get("ext") not in ("vtt", "srt"):
        return None
    try:
        with _ydl(auth) as ydl:
            raw = ydl.urlopen(entry["url"]).read().decode("utf-8", "replace")
    except Exception as e:
        raise _friendly(e) from e
    cues = parse(raw)
    return (cues, f"{kind} captions ({key})") if cues else None


def download_video(url: str, workdir: Path, need_video: bool, need_audio: bool,
                   auth: dict | None = None) -> Path:
    if need_video and need_audio:
        fmt = "b[height<=720]/bv*[height<=720]+ba/b"
    elif need_video:
        fmt = "bv*[height<=720]/b[height<=720]/bv*/b"
    else:
        fmt = "ba/b"
    _log(f"downloading ({'video' if need_video else ''}{'+' if need_video and need_audio else ''}{'audio' if need_audio else ''})...")
    opts = {"skip_download": False, "format": fmt, "outtmpl": str(workdir / "media.%(ext)s"), **(auth or {})}
    try:
        with _ydl(opts) as ydl:
            ydl.extract_info(url, download=True)
    except Exception as e:
        raise _friendly(e) from e
    files = [p for p in workdir.glob("media.*") if p.suffix not in (".part", ".ytdl")]
    if not files:
        raise RuntimeError("download failed")
    return files[0]


# --------------------------------------------------------------------------- local files


def ffprobe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def local_meta(path: Path, probe: dict) -> Meta:
    fmt = probe.get("format", {})
    tags = fmt.get("tags", {}) or {}
    return Meta(
        title=tags.get("title") or path.stem,
        source=str(path),
        duration=float(fmt["duration"]) if fmt.get("duration") else None,
    )


def local_captions(path: Path, probe: dict, lang: str | None) -> tuple[list[Cue], str] | None:
    # 1) sidecar files: video.srt, video.en.vtt, ...
    side = sorted(path.parent.glob(f"{path.stem}*.vtt")) + sorted(path.parent.glob(f"{path.stem}*.srt"))
    if lang:
        side.sort(key=lambda p: lang not in p.name)
    for p in side:
        cues = parse(p.read_text(errors="replace"))
        if cues:
            return cues, f"sidecar subtitles ({p.name})"
    # 2) embedded text subtitle streams
    subs = [s for s in probe.get("streams", []) if s.get("codec_type") == "subtitle"
            and s.get("codec_name") in ("subrip", "webvtt", "mov_text", "ass", "ssa", "text")]
    if lang:
        subs.sort(key=lambda s: (s.get("tags", {}) or {}).get("language", "")[:2] != lang[:2])
    for s in subs:
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{s['index']}", "-f", "webvtt", "-"],
            capture_output=True, text=True,
        )
        cues = parse(r.stdout)
        if cues:
            return cues, f"embedded subtitles (stream {s['index']})"
    return None


# --------------------------------------------------------------------------- Whisper fallback


def whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def whisper_transcribe(media: Path, workdir: Path, model: str, lang: str | None) -> tuple[list[Cue], str]:
    from faster_whisper import WhisperModel

    wav = workdir / "audio.wav"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", str(wav)],
        check=True,
    )
    _log(f"transcribing locally with faster-whisper '{model}' (CPU, may take a while)...")
    wm = WhisperModel(model, device="auto", compute_type="int8")
    segments, info = wm.transcribe(str(wav), language=lang, vad_filter=True)
    cues = [Cue(s.start, s.end, s.text.strip()) for s in segments if s.text.strip()]
    return cues, f"local Whisper transcription ({model}, lang={info.language})"


def has_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
