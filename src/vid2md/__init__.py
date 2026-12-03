"""vid2md: videos -> compact Markdown (captions + local OCR of on-screen text)."""

from .core import Options, convert

__all__ = ["Options", "convert"]
__version__ = "0.1.0"
