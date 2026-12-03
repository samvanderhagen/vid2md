"""MCP server exposing vid2md to Claude (or any MCP client)."""

from __future__ import annotations

import anyio
try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from .core import Options, convert

mcp = _Server("vid2md")


@mcp.tool()
async def video_to_markdown(
    source: str,
    frames: bool = False,
    lang: str | None = None,
    keep_frames_dir: str | None = None,
    description: bool = False,
    cookies_from_browser: str | None = None,
) -> str:
    """Convert a video into compact Markdown WITHOUT spending vision tokens.

    Uses the platform's captions (YouTube etc.) or embedded/sidecar subtitles; falls back to local
    Whisper if installed. With frames=True it also extracts on-screen text (slides, code, labels)
    using scene-change keyframes + local Tesseract OCR, interleaved with the transcript by timestamp.

    Args:
        source: video URL (anything yt-dlp supports) or absolute path to a local video file.
        frames: also OCR on-screen text. Slower (downloads the video at <=720p). Use when visuals matter.
        lang: preferred transcript language code, e.g. "en" or "pt".
        keep_frames_dir: save the unique keyframes here so you can view only the few you really need.
        description: include the video description.
        cookies_from_browser: only if YouTube blocks requests ("confirm you're not a bot"):
            reuse the user's browser login, e.g. "firefox" or "chrome". Ask the user first.
    """
    opt = Options(frames=frames, lang=lang, keep_frames=keep_frames_dir, description=description,
                  cookies_from_browser=cookies_from_browser)
    return await anyio.to_thread.run_sync(convert, source, opt)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
