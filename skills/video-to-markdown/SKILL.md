---
name: video-to-markdown
description: Use whenever the user shares a video link (YouTube, Vimeo, etc.) or a local video file and wants it transcribed, summarized, explained or searched. Converts the video to compact Markdown with captions and locally OCR'd on-screen text, so no vision tokens are spent on frames.
---

# Video to Markdown (vid2md)

Never "watch" a video by reading many frames as images: that costs thousands of tokens per frame.
Convert it to text first, then work from the text.

## How

Prefer the `video_to_markdown` MCP tool if it is available. Otherwise run the CLI:

```bash
vid2md "<url-or-path>"                 # transcript only (fastest, cheapest)
vid2md "<url-or-path>" --frames        # + on-screen text (slides, code, charts labels) via local OCR
vid2md "<url-or-path>" -o video.md     # save to file, then read parts of it
```

Options: `-l pt` preferred transcript language, `--description` include description,
`--keep-frames DIR` save unique keyframes.

## Choosing

- Talk, podcast, interview, vlog: transcript only.
- Lecture with slides, coding tutorial, screen recording, presentation: add `--frames`.
- If the OCR text of a specific moment is garbled and the visual really matters, rerun with
  `--keep-frames DIR` and Read **only** the one or two images you need (filenames are timestamps).

## Notes

- Output marks the transcript source (manual captions, auto captions, embedded subs or local Whisper).
  Auto captions and OCR can contain errors; say so when precision matters.
- For long videos, write to a file with `-o` and read it in chunks instead of loading everything.
- If YouTube blocks the request ("confirm you're not a bot" / 429), ask the user before retrying with
  `--cookies-from-browser firefox` (or chrome/brave): it reads their browser's YouTube login.
