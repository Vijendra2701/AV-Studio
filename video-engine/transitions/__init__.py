"""Allowlisted transition catalog mapping creative styles to safe FFmpeg xfade transitions."""

from __future__ import annotations

SAFE_XFADE_MAP: dict[str, str] = {
    "fade": "fade",
    "cross_dissolve": "dissolve",
    "zoom": "zoomin",
    "slide_left": "slideleft",
    "slide_right": "slideright",
    "wipe": "wipeleft",
    "blur": "smoothleft",
    "spin": "radial",
    "glitch": "pixelize",
    "flash": "fadewhite",
    "whip_pan": "slideleft",
    "beat_sync": "circleopen",
}


def resolve_xfade_name(style: str) -> str:
    """Return validated FFmpeg xfade transition name."""
    return SAFE_XFADE_MAP.get(style, "dissolve")
