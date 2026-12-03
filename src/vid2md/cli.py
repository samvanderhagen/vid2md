from __future__ import annotations

import argparse
import sys

from .core import Options, convert


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="vid2md",
        description="Turn a video (URL or local file) into compact Markdown: captions + on-screen text via local OCR.",
    )
    p.add_argument("source", help="video URL (YouTube, Vimeo, ... anything yt-dlp supports) or local file")
    p.add_argument("-o", "--output", help="write Markdown here instead of stdout")
    p.add_argument("-f", "--frames", action="store_true", help="also OCR on-screen text (slides, code, labels)")
    p.add_argument("-l", "--lang", help="preferred transcript language (e.g. en, pt)")
    p.add_argument("--ocr-lang", default="eng+por", help="tesseract languages (default: eng+por)")
    p.add_argument("--no-whisper", action="store_true", help="never fall back to local Whisper")
    p.add_argument("--whisper-model", default="small", help="faster-whisper model (tiny/base/small/medium/large-v3)")
    p.add_argument("--paragraph-seconds", type=float, default=45.0)
    p.add_argument("--scene", type=float, default=0.3, help="scene-change threshold, lower = more frames")
    p.add_argument("--max-gap", type=float, default=20.0, help="sample a frame at least every N seconds")
    p.add_argument("--keep-frames", metavar="DIR", help="save the unique keyframes here")
    p.add_argument("--description", action="store_true", help="include the video description")
    p.add_argument("--cookies-from-browser", metavar="BROWSER",
                   help="reuse your browser's YouTube login if blocked (firefox, chrome, brave, firefox:PROFILE)")
    p.add_argument("--cookies", metavar="FILE", help="Netscape cookies.txt file")
    a = p.parse_args(argv)

    try:
        md = convert(a.source, Options(
            frames=a.frames, lang=a.lang, ocr_lang=a.ocr_lang, whisper=not a.no_whisper,
            whisper_model=a.whisper_model, paragraph_seconds=a.paragraph_seconds, scene=a.scene,
            max_gap=a.max_gap, keep_frames=a.keep_frames, description=a.description,
            cookies_from_browser=a.cookies_from_browser, cookies=a.cookies,
        ))
    except Exception as e:
        print(f"[vid2md] error: {e}", file=sys.stderr)
        return 1
    if a.output:
        with open(a.output, "w", encoding="utf-8") as fh:
            fh.write(md)
        print(f"[vid2md] wrote {a.output} (~{len(md) // 4} tokens)", file=sys.stderr)
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
