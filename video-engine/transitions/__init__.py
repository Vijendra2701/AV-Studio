"""Allowlisted transition catalog mapping all 27 creative styles to FFmpeg xfade/audio transitions (Section 7)."""

from __future__ import annotations

SAFE_XFADE_MAP: dict[str, str] = {
    "fade": "fade",
    "fade_in": "fade",
    "fade_out": "fade",
    "cross_dissolve": "dissolve",
    "dip_to_black": "fadeblack",
    "dip_to_white": "fadewhite",
    "zoom": "zoomin",
    "smooth_zoom": "zoomin",
    "slide": "slideleft",
    "slide_left": "slideleft",
    "slide_right": "slideright",
    "swipe": "slideleft",
    "push": "smoothleft",
    "wipe": "wipeleft",
    "blur": "smoothleft",
    "motion_blur": "smoothleft",
    "spin": "radial",
    "glitch": "pixelize",
    "flash": "fadewhite",
    "light_leak": "fadewhite",
    "film_burn": "fadegrays",
    "mask": "circlecrop",
    "whip_pan": "slideleft",
    "match_cut": "dissolve",
    "jump_cut": "fade",
    "seamless": "dissolve",
    "speed_ramp": "zoomin",
    "camera_move": "smoothleft",
    "l_cut": "dissolve",
    "j_cut": "dissolve",
    "audio_crossfade": "fade",
    "beat_sync": "circleopen",
}


def resolve_xfade_name(style: str) -> str:
    """Return validated FFmpeg xfade transition name."""
    return SAFE_XFADE_MAP.get((style or "cross_dissolve").lower(), "dissolve")
