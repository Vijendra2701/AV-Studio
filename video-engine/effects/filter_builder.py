"""Allowlisted FFmpeg video effect filtergraph builders."""

from __future__ import annotations

from av_backend.schemas.editing_plan import (
    ColorGradeOperation,
    KeyframeAnimationOperation,
    TimedVideoAdjustmentOperation,
    TransformOperation,
    VideoEnhancementOperation,
)
from av_video.effects.stabilizer import STABILIZATION_PRESETS, has_cas_filter

COLOR_PRESET_PARAMS: dict[str, dict[str, float]] = {
    "none": {"brightness": 0.0, "contrast": 1.0, "saturation": 1.0, "gamma": 1.0, "temp": 0.0, "vignette": 0.0},
    "natural": {"brightness": 0.01, "contrast": 1.04, "saturation": 1.05, "gamma": 1.0, "temp": 0.02, "vignette": 0.0},
    "cinematic": {"brightness": 0.01, "contrast": 1.14, "saturation": 1.10, "gamma": 0.96, "temp": 0.10, "vignette": 0.28},
    "cinematic_warm": {"brightness": 0.02, "contrast": 1.12, "saturation": 1.12, "gamma": 0.96, "temp": 0.14, "vignette": 0.25},
    "warm": {"brightness": 0.02, "contrast": 1.06, "saturation": 1.12, "gamma": 1.02, "temp": 0.18, "vignette": 0.10},
    "cinematic_cool": {"brightness": 0.0, "contrast": 1.14, "saturation": 0.95, "gamma": 0.98, "temp": -0.15, "vignette": 0.25},
    "cool": {"brightness": 0.0, "contrast": 1.06, "saturation": 0.98, "gamma": 1.0, "temp": -0.16, "vignette": 0.10},
    "luxury": {"brightness": -0.02, "contrast": 1.18, "saturation": 0.96, "gamma": 0.94, "temp": 0.08, "vignette": 0.35},
    "moody": {"brightness": -0.04, "contrast": 1.22, "saturation": 0.86, "gamma": 0.92, "temp": -0.06, "vignette": 0.42},
    "vibrant_social": {"brightness": 0.04, "contrast": 1.10, "saturation": 1.28, "gamma": 1.02, "temp": 0.05, "vignette": 0.0},
    "bright_youtube": {"brightness": 0.05, "contrast": 1.08, "saturation": 1.18, "gamma": 1.04, "temp": 0.04, "vignette": 0.0},
    "moody_contrast": {"brightness": -0.05, "contrast": 1.25, "saturation": 0.85, "gamma": 0.90, "temp": -0.05, "vignette": 0.45},
    "dark_cinematic": {"brightness": -0.07, "contrast": 1.28, "saturation": 0.84, "gamma": 0.88, "temp": -0.08, "vignette": 0.52},
    "documentary": {"brightness": 0.01, "contrast": 1.10, "saturation": 0.92, "gamma": 0.98, "temp": -0.03, "vignette": 0.15},
    "clean_corporate": {"brightness": 0.03, "contrast": 1.05, "saturation": 1.04, "gamma": 1.0, "temp": 0.02, "vignette": 0.0},
    "professional_corporate": {"brightness": 0.03, "contrast": 1.07, "saturation": 1.04, "gamma": 1.0, "temp": 0.02, "vignette": 0.0},
    "black_and_white": {"brightness": 0.01, "contrast": 1.18, "saturation": 0.0, "gamma": 0.98, "temp": 0.0, "vignette": 0.2},
    "vintage": {"brightness": 0.02, "contrast": 1.05, "saturation": 0.84, "gamma": 1.08, "temp": 0.20, "vignette": 0.32},
    "vintage_film": {"brightness": 0.02, "contrast": 1.06, "saturation": 0.82, "gamma": 1.08, "temp": 0.22, "vignette": 0.35},
    "film_look": {"brightness": 0.0, "contrast": 1.15, "saturation": 0.90, "gamma": 0.96, "temp": 0.10, "vignette": 0.30},
    "teal_orange": {"brightness": 0.0, "contrast": 1.16, "saturation": 1.14, "gamma": 0.97, "temp": 0.08, "vignette": 0.24},
    "travel": {"brightness": 0.04, "contrast": 1.10, "saturation": 1.24, "gamma": 1.02, "temp": 0.10, "vignette": 0.12},
    "wedding": {"brightness": 0.04, "contrast": 1.04, "saturation": 1.06, "gamma": 1.05, "temp": 0.14, "vignette": 0.15},
    "product_ad": {"brightness": 0.03, "contrast": 1.14, "saturation": 1.16, "gamma": 1.0, "temp": 0.03, "vignette": 0.10},
}


def build_scale_pad_or_reframe(
    target_w: int,
    target_h: int,
    src_w: int | None,
    src_h: int | None,
    smart_reframe: bool = False,
    subject_center_x: float = 0.5,
    subject_center_y: float = 0.5,
) -> list[str]:
    """
    Build deterministic scale + crop (for smart reframe) or scale + pad filter chain
    to guarantee exact output dimensions without aspect distortion.
    """
    filters: list[str] = []
    if smart_reframe and src_w and src_h and src_w > 0 and src_h > 0:
        src_ar = src_w / src_h
        tgt_ar = target_w / target_h
        if abs(src_ar - tgt_ar) > 0.05:
            # Cover-scale then crop centered around tracked subject/face coordinates
            if src_ar > tgt_ar:
                scaled_h = target_h
                scaled_w = max(target_w, int(round(scaled_h * src_ar / 2) * 2))
            else:
                scaled_w = target_w
                scaled_h = max(target_h, int(round(scaled_w / src_ar / 2) * 2))
            max_x = max(0, scaled_w - target_w)
            max_y = max(0, scaled_h - target_h)
            crop_x = int(max(0, min(max_x, round(subject_center_x * scaled_w - target_w / 2.0))))
            crop_y = int(max(0, min(max_y, round(subject_center_y * scaled_h - target_h / 2.0))))
            filters.append(f"scale={scaled_w}:{scaled_h}:flags=lanczos")
            filters.append(f"crop={target_w}:{target_h}:{crop_x}:{crop_y}")
            filters.append("setsar=1")
            return filters

    # Clean aspect-preserving fit inside target frame (cover when nearly matching, fit+dark-blur or pad otherwise)
    filters.append(f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease:flags=lanczos")
    filters.append(f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black")
    filters.append("setsar=1")
    return filters


def build_transform_filters(
    op: TransformOperation,
    src_w: int | None = None,
    src_h: int | None = None,
    skip_inline_deshake: bool = False,
) -> list[str]:
    filters: list[str] = []
    if op.crop_box_normalized and src_w and src_h:
        bx, by, bw, bh = op.crop_box_normalized
        cw = max(32, int(round(src_w * max(0.1, min(1.0, bw))) // 2 * 2))
        ch = max(32, int(round(src_h * max(0.1, min(1.0, bh))) // 2 * 2))
        cx = max(0, min(src_w - cw, int(round(src_w * bx))))
        cy = max(0, min(src_h - ch, int(round(src_h * by))))
        filters.append(f"crop={cw}:{ch}:{cx}:{cy}")
    if op.rotate_degrees == 90:
        filters.append("transpose=1")
    elif op.rotate_degrees == 180:
        filters.append("transpose=1,transpose=1")
    elif op.rotate_degrees == 270:
        filters.append("transpose=2")
    if op.flip_horizontal:
        filters.append("hflip")
    if op.flip_vertical:
        filters.append("vflip")
    if op.stabilize and not skip_inline_deshake and not op.stabilize_ranges:
        preset = STABILIZATION_PRESETS.get(op.stabilization_strength or "medium", STABILIZATION_PRESETS["medium"])
        filters.append(f"deshake=rx={preset['deshake_rx']}:ry={preset['deshake_ry']}")
    return filters


def build_color_grade_filters(op: ColorGradeOperation) -> list[str]:
    base = dict(COLOR_PRESET_PARAMS.get(op.preset, COLOR_PRESET_PARAMS["none"]))
    if op.preset == "custom":
        brightness = op.brightness
        contrast = op.contrast
        saturation = op.saturation
        gamma = op.gamma
        temp = op.temperature_shift
        vignette = op.vignette
    else:
        brightness = max(-0.5, min(0.5, base["brightness"] + op.brightness))
        contrast = max(0.5, min(2.0, base["contrast"] * op.contrast))
        saturation = max(0.0, min(2.5, base["saturation"] * op.saturation * (1.0 + op.vibrance * 0.25)))
        gamma = max(0.5, min(2.0, base["gamma"] * op.gamma))
        temp = max(-1.0, min(1.0, base["temp"] + op.temperature_shift))
        vignette = max(0.0, min(1.0, max(base["vignette"], op.vignette)))

    filters: list[str] = [
        f"eq=brightness={brightness:.3f}:contrast={contrast:.3f}:saturation={saturation:.3f}:gamma={gamma:.3f}"
    ]
    if abs(temp) > 0.02 or abs(op.tint_shift) > 0.02:
        rs = max(-0.4, min(0.4, temp * 0.25))
        bs = max(-0.4, min(0.4, -temp * 0.25))
        gs = max(-0.3, min(0.3, -op.tint_shift * 0.22))
        if op.preset == "teal_orange":
            filters.append("colorbalance=rs=-0.12:bs=0.14:rh=0.14:bh=-0.12")
        else:
            filters.append(f"colorbalance=rs={rs:.3f}:gs={gs:.3f}:bs={bs:.3f}:rm={rs * 0.6:.3f}:bm={bs * 0.6:.3f}")
    if vignette > 0.02:
        angle = 3.14159 / (3.0 + (1.0 - vignette) * 4.0)
        filters.append(f"vignette=angle={angle:.3f}")
    return filters


def build_enhancement_filters(op: VideoEnhancementOperation, ffmpeg_bin: str = "ffmpeg") -> list[str]:
    if op.quality_mode == "off" and not (
        op.denoise or op.low_light_boost or op.overexposed_recovery or op.deblur
        or op.sharpen > 0.01 or op.background_blur or op.frame_interpolate_fps
        or abs(op.brightness) > 0.01 or abs(op.contrast - 1.0) > 0.02
    ):
        return []

    filters: list[str] = []
    if op.flicker_reduction:
        filters.append("deflicker=mode=am:size=5")

    if op.denoise or op.quality_mode == "maximum":
        if op.quality_mode == "maximum":
            filters.append("hqdn3d=2.0:1.5:3.0:2.2")
        else:
            filters.append("hqdn3d=1.6:1.2:2.4:1.8")
    elif op.deblock and not op.deblur:
        filters.append("hqdn3d=0.6:0.5:1.0:0.8")

    # Exposure, shadow lift, highlight recovery & skin-safe clarity
    br = op.brightness
    con = op.contrast
    sat = op.saturation
    gam = 1.0
    if op.low_light_boost:
        br = min(0.30, br + 0.075)
        gam = max(gam, 1.22)
        con = max(con, 1.06)
    elif op.overexposed_recovery:
        br = max(-0.25, br - 0.055)
        gam = min(gam, 0.88)
        con = max(con, 1.06)
    if abs(br) > 0.005 or abs(con - 1.0) > 0.01 or abs(sat - 1.0) > 0.01 or abs(gam - 1.0) > 0.01:
        filters.append(f"eq=brightness={br:.3f}:contrast={con:.3f}:saturation={sat:.3f}:gamma={gam:.3f}")

    if abs(op.white_balance_rs) > 0.015 or abs(op.white_balance_gs) > 0.015 or abs(op.white_balance_bs) > 0.015:
        filters.append(
            f"colorbalance=rs={op.white_balance_rs:.3f}:gs={op.white_balance_gs:.3f}:bs={op.white_balance_bs:.3f}:"
            f"rm={op.white_balance_rs * 0.5:.3f}:gm={op.white_balance_gs * 0.5:.3f}:bm={op.white_balance_bs * 0.5:.3f}"
        )

    sharp_amt = max(
        op.sharpen,
        0.65 if op.deblur else (0.35 if op.quality_mode == "maximum" else (0.22 if op.quality_mode == "high" else 0.0)),
    )
    if sharp_amt > 0.01 or op.face_clarity > 0.05:
        if has_cas_filter(ffmpeg_bin):
            cas_str = min(0.85, max(sharp_amt * 0.55, op.face_clarity * 0.42))
            filters.append(f"cas=strength={cas_str:.2f}")
        if sharp_amt > 0.35:
            k_sz = 7 if op.deblur else 5
            unsharp_amt = min(1.4, sharp_amt * (1.15 if op.deblur else 0.70))
            filters.append(f"unsharp={k_sz}:{k_sz}:{unsharp_amt:.2f}:3:3:0.0")

    if op.background_blur:
        filters.append("boxblur=luma_radius=1:luma_power=1")
    if op.frame_interpolate_fps and op.frame_interpolate_fps >= 24.0:
        filters.append(f"minterpolate=fps={int(round(op.frame_interpolate_fps))}:mi_mode=blend")
    return filters


def build_timed_video_adjustment_filters(op: TimedVideoAdjustmentOperation, ffmpeg_bin: str = "ffmpeg") -> list[str]:
    filters: list[str] = []
    if op.low_light_boost or abs(op.brightness) > 0.005 or abs(op.contrast - 1.0) > 0.01 or abs(op.saturation - 1.0) > 0.01:
        br = min(0.35, op.brightness + (0.09 if op.low_light_boost else 0.0))
        gam = 1.24 if op.low_light_boost else 1.0
        filters.append(f"eq=brightness={br:.3f}:contrast={op.contrast:.3f}:saturation={op.saturation:.3f}:gamma={gam:.3f}")
    if op.sharpen > 0.05:
        if has_cas_filter(ffmpeg_bin):
            filters.append(f"cas=strength={min(0.6, op.sharpen * 0.4):.2f}")
        else:
            filters.append(f"unsharp=5:5:{min(1.5, op.sharpen):.2f}:3:3:0.0")
    return filters


def build_keyframe_motion_filters(
    op: KeyframeAnimationOperation,
    width: int,
    height: int,
    fps: float,
    duration_seconds: float,
) -> list[str]:
    """Generate smooth animated zoom/pan expression via FFmpeg zoompan."""
    frames = max(1, int(round(duration_seconds * fps)))
    s0 = max(1.0, op.start_scale)
    s1 = max(1.0, op.end_scale)
    if op.effect == "ken_burns_zoom_out":
        z_expr = f"max(1.0,{s1:.3f}-{(s1 - 1.0) / frames:.6f}*on)"
    elif op.effect in {"pan_left", "pan_right"}:
        z_expr = f"{max(1.12, s1):.3f}"
    else:
        z_expr = f"min({max(1.12, s1):.3f},{s0:.3f}+{(max(1.12, s1) - s0) / frames:.6f}*on)"

    if op.effect == "pan_left":
        x_expr = f"(iw-iw/zoom)*(1-on/{frames})"
    elif op.effect == "pan_right":
        x_expr = f"(iw-iw/zoom)*(on/{frames})"
    else:
        x_expr = "iw/2-(iw/zoom/2)"

    return [
        f"zoompan=z='{z_expr}':x='{x_expr}':y='ih/2-(ih/zoom/2)':d=1:s={width}x{height}:fps={fps:.2f}"
    ]
