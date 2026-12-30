"""Precise Multi-Timestamp, Playback-Cursor & Context-Based Timeline Editing Parser."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from av_backend.schemas.editing_plan import (
    BackgroundMusicOperation,
    BrollOverlayOperation,
    CameraMotionOperation,
    FreezeFrameOperation,
    LogoOverlayOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    PrivacyBlurOperation,
    TextOverlayOperation,
    TimeRangeSetting,
    TimedAudioAdjustmentOperation,
    TimedVideoAdjustmentOperation,
    TransitionOperation,
    TrimOperation,
)

TIME_COLON_RE = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.(\d{1,3}))?\b")
RANGE_WORD_PAT = (
    r"(?:from|between|during)\s+([^\s,]+(?:\s*(?:min(?:ute)?s?|sec(?:ond)?s?|s|ms|मिनट|सेकंड))?)\s+"
    r"(?:to|and|until|till|-)\s+([^\s,;]+(?:\s*(?:min(?:ute)?s?|sec(?:ond)?s?|s|ms|मिनट|सेकंड))?)"
)
HINGLISH_RANGE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:se|से)\s*(\d+(?:\.\d+)?)\s*(?:sec(?:ond)?s?|s|tak|तक|सेकंड)?\b",
    re.IGNORECASE,
)
AT_TIME_RE = re.compile(
    r"(?:\b(?:at|after|around|starting\s+at|from|on)\s+)(\d{1,2}:\d{2}(?::\d{2})?(?:\.\d{1,3})?|\d+(?:\.\d+)?\s*(?:milliseconds?|ms|minutes?|mins?|seconds?|secs?|s|मिनट|सेकंड)?)\b"
    r"|\b(\d+(?:\.\d+)?)\s*(?:second|seconds|sec|s|सेकंड)\s*(?:par|pe|mein|me|पर|में)\b",
    re.IGNORECASE,
)
FOR_DUR_RE = re.compile(
    r"\b(?:for|duration(?:\s+of)?)\s+(\d+(?:\.\d+)?)\s*(?:milliseconds?|ms|minutes?|mins?|seconds?|secs?|s|सेकंड)\b"
    r"|\b(\d+(?:\.\d+)?)\s*(?:second|seconds|sec|सेकंड)\s+(?:ke\s+liye|tak)\b",
    re.IGNORECASE,
)
LAST_X_RE = re.compile(
    r"\b(?:during\s+the\s+|in\s+the\s+|for\s+the\s+)?(?:last|aakhri|aakhiri|final|ending)\s+(\d+(?:\.\d+)?)\s*(?:seconds?|sec|secs?|s|सेकंड)\b",
    re.IGNORECASE,
)
FIRST_X_RE = re.compile(
    r"\b(?:during\s+the\s+|in\s+the\s+|for\s+the\s+)?(?:first|opening|starting|shuru\s+ke)\s+(\d+(?:\.\d+)?)\s*(?:seconds?|sec|secs?|s|सेकंड)\b",
    re.IGNORECASE,
)
HERE_MARKERS_RE = re.compile(
    r"\b(?:here|current\s+timestamp|this\s+timestamp|this\s+moment|this\s+point|from\s+here|yahan(?:\s+se)?|is\s+time\s+(?:par|pe)|is\s+jagah)\b",
    re.IGNORECASE,
)


def parse_timestamp_token(raw: str) -> float | None:
    tok = raw.strip().lower()
    if not tok:
        return None
    m_colon = TIME_COLON_RE.fullmatch(tok)
    if m_colon:
        p1 = int(m_colon.group(1))
        p2 = int(m_colon.group(2))
        p3 = m_colon.group(3)
        ms = m_colon.group(4)
        frac = float(f"0.{ms}") if ms else 0.0
        if p3 is not None:
            return round(p1 * 3600.0 + p2 * 60.0 + int(p3) + frac, 3)
        return round(p1 * 60.0 + p2 + frac, 3)

    m_ms = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:milliseconds?|ms)", tok)
    if m_ms:
        return round(float(m_ms.group(1)) / 1000.0, 3)

    m_min = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|min|मिनट)", tok)
    if m_min:
        return round(float(m_min.group(1)) * 60.0, 3)

    m_sec = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|sec|s|सेकंड)?", tok)
    if m_sec:
        return round(float(m_sec.group(1)), 3)
    return None


@dataclass
class TimedSpeedRange:
    start_seconds: float
    end_seconds: float
    speed: float


@dataclass
class TimedEditDirectives:
    cut_ranges: list[tuple[float, float]] = field(default_factory=list)
    speed_ranges: list[TimedSpeedRange] = field(default_factory=list)
    freeze_ops: list[FreezeFrameOperation] = field(default_factory=list)
    stabilize_ranges: list[TimeRangeSetting] = field(default_factory=list)
    video_adjustments: list[TimedVideoAdjustmentOperation] = field(default_factory=list)
    audio_adjustments: list[TimedAudioAdjustmentOperation] = field(default_factory=list)
    music_cues: list[BackgroundMusicOperation] = field(default_factory=list)
    camera_ops: list[CameraMotionOperation] = field(default_factory=list)
    text_ops: list[TextOverlayOperation] = field(default_factory=list)
    motion_graphics: list[MotionGraphicOperation] = field(default_factory=list)
    meme_ops: list[MemeEffectOperation] = field(default_factory=list)
    broll_ops: list[BrollOverlayOperation] = field(default_factory=list)
    privacy_blurs: list[PrivacyBlurOperation] = field(default_factory=list)
    transitions: list[TransitionOperation] = field(default_factory=list)
    logo_ops: list[LogoOverlayOperation] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    has_explicit_timed_ops: bool = False


def split_instruction_clauses(text: str) -> list[str]:
    """Split multi-command prompts safely without breaking ranges ('between 5 and 15') or color terms."""
    norm = re.sub(r"\s+", " ", text.strip())
    # Split on semicolon/newline/comma first (preserving decimal commas nowhere near digits)
    prelim: list[str] = []
    buf = []
    in_quotes = False
    for ch in norm:
        if ch in {'"', '“', '”', "'"}:
            in_quotes = not in_quotes
        if not in_quotes and ch in {",", ";", "\n"}:
            part = "".join(buf).strip()
            if part:
                prelim.append(part)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        prelim.append(tail)

    clauses: list[str] = []
    connector_re = re.compile(
        r"\s+\b(?:and|then|aur|phir|uske\s+baad)\b\s+(?=(?:at|from|between|during|in\s+the|when|whenever|jab|remove|cut|add|apply|improve|mute|blur|replace|change|freeze|zoom)\b)",
        re.IGNORECASE,
    )
    for chunk in prelim:
        sub = connector_re.split(chunk)
        for s in sub:
            st = s.strip()
            if st:
                clauses.append(st)
    return clauses or [norm]


def _extract_clause_time_bounds(
    clause: str,
    total_duration: float,
    current_playback_seconds: float | None,
    selected_start_seconds: float | None,
    selected_end_seconds: float | None,
    default_span: float = 2.5,
) -> tuple[float | None, float | None, float | None, bool, bool]:
    """
    Return (start_s, end_s, explicit_dur_s, is_numeric_explicit, used_cursor_or_relative).
    Raises ValueError on clearly invalid / out-of-duration numeric timestamps.
    """
    dur_m = FOR_DUR_RE.search(clause)
    explicit_dur: float | None = None
    if dur_m:
        val_tok = dur_m.group(1) or dur_m.group(2)
        explicit_dur = parse_timestamp_token(dur_m.group(0).replace("for ", "").replace("duration of ", "").strip()) or (
            float(val_tok) if val_tok else None
        )

    # 1. Last X seconds / First X seconds
    last_m = LAST_X_RE.search(clause)
    if last_m:
        span = float(last_m.group(1))
        if span > total_duration + 0.5:
            raise ValueError(f"Requested 'last {span:.1f}s' exceeds video duration ({total_duration:.1f}s).")
        st = round(max(0.0, total_duration - span), 3)
        return st, round(total_duration, 3), round(total_duration - st, 3), True, True

    first_m = FIRST_X_RE.search(clause)
    if first_m:
        span = float(first_m.group(1))
        if span > total_duration + 0.5:
            raise ValueError(f"Requested 'first {span:.1f}s' exceeds video duration ({total_duration:.1f}s).")
        return 0.0, round(min(total_duration, span), 3), round(min(total_duration, span), 3), True, True

    # 2. Range ("from 2 to 6 seconds", "between 00:12 and 00:18", "10 se 15 second tak")
    m_h = HINGLISH_RANGE_RE.search(clause)
    if m_h:
        s0 = float(m_h.group(1))
        e0 = float(m_h.group(2))
        if s0 >= e0:
            raise ValueError(f"Invalid time range {s0:.1f}s to {e0:.1f}s.")
        if s0 > total_duration + 0.25:
            raise ValueError(f"Requested timestamp {s0:.1f}s exceeds video duration ({total_duration:.1f}s).")
        return round(s0, 3), round(min(total_duration, e0), 3), round(min(total_duration, e0) - s0, 3), True, False

    m_r = re.search(RANGE_WORD_PAT, clause, re.IGNORECASE)
    if m_r:
        t1 = parse_timestamp_token(m_r.group(1))
        t2 = parse_timestamp_token(m_r.group(2))
        if t1 is not None and t2 is not None:
            if t1 >= t2:
                raise ValueError(f"Invalid time range {t1:.1f}s to {t2:.1f}s: start must be before end.")
            if t1 > total_duration + 0.25:
                raise ValueError(f"Requested timestamp {t1:.1f}s exceeds video duration ({total_duration:.1f}s).")
            return round(t1, 3), round(min(total_duration, t2), 3), round(min(total_duration, t2) - t1, 3), True, False

    # 3. Playback cursor / explicit preview range ("here", "yahan", "is time par")
    if HERE_MARKERS_RE.search(clause):
        if selected_start_seconds is not None:
            st = max(0.0, min(total_duration - 0.1, float(selected_start_seconds)))
            if selected_end_seconds and selected_end_seconds > st:
                en = float(selected_end_seconds)
            elif re.search(r"\b(?:start|cut)\b.{0,18}\bfrom\s+here\b", clause, re.IGNORECASE) and explicit_dur is None:
                en = total_duration
            else:
                en = min(total_duration, st + (explicit_dur or default_span))
            en = min(total_duration, max(st + 0.3, en))
            return round(st, 3), round(en, 3), round(en - st, 3), False, True
        if current_playback_seconds is not None:
            if current_playback_seconds > total_duration + 0.25:
                raise ValueError(f"Current playback position {current_playback_seconds:.1f}s exceeds video duration ({total_duration:.1f}s).")
            st = round(max(0.0, min(total_duration - 0.1, float(current_playback_seconds))), 3)
            if re.search(r"\b(?:start|cut)\b.{0,18}\bfrom\s+here\b", clause, re.IGNORECASE) and explicit_dur is None:
                en = round(total_duration, 3)
            else:
                en = round(min(total_duration, st + (explicit_dur or default_span)), 3)
            return st, en, round(en - st, 3), False, True
        raise ValueError("No preview timestamp selected for 'here'. Pause at the target frame or use 'Use Current Timestamp'.")

    # 4. Point timestamp ("at 3 seconds", "at 00:01:25", "5 second par")
    # Strip "for X seconds" before finding the anchor time so "at 4 seconds for 3 seconds" grabs 4.0s!
    clause_no_for = FOR_DUR_RE.sub(" ", clause)
    m_at = AT_TIME_RE.search(clause_no_for)
    if m_at:
        raw_t = (m_at.group(1) or m_at.group(2) or "").strip()
        t_val = parse_timestamp_token(raw_t)
        if t_val is not None:
            if t_val > total_duration + 0.25:
                raise ValueError(f"Requested timestamp {t_val:.1f}s exceeds video duration ({total_duration:.1f}s).")
            st = round(max(0.0, min(total_duration - 0.05, t_val)), 3)
            dur = explicit_dur or default_span
            en = round(min(total_duration, max(st + 0.3, st + dur)), 3)
            return st, en, explicit_dur or round(en - st, 3), True, False

    # 5. Relative words ("beginning", "middle", "end")
    low = clause.lower()
    if re.search(r"\b(?:beginning|at the start|shuru mein|opening)\b", low):
        dur = explicit_dur or default_span
        return 0.0, round(min(total_duration, dur), 3), dur, False, True
    if re.search(r"\b(?:in the middle|middle|beech mein)\b", low):
        st = round(max(0.0, total_duration * 0.5 - 0.8), 3)
        dur = explicit_dur or default_span
        return st, round(min(total_duration, st + dur), 3), dur, False, True
    if re.search(r"\b(?:when the video ends|at the end|ending mein|aakhir mein)\b", low):
        dur = explicit_dur or min(3.0, max(1.0, total_duration * 0.25))
        st = round(max(0.0, total_duration - dur), 3)
        return st, round(total_duration, 3), dur, False, True

    return None, None, explicit_dur, False, False


def _find_spoken_keyword_matches(
    keyword_patterns: list[str],
    media_analyses: list[dict[str, Any]],
) -> list[tuple[float, float, str]]:
    """Locate exact spoken word timestamps inside ASR transcript words/segments."""
    matches: list[tuple[float, float, str]] = []
    for analysis in media_analyses:
        for seg in analysis.get("transcript") or []:
            words = seg.get("words") or []
            seg_text = str(seg.get("text") or "")
            if words:
                for w in words:
                    wt = str(w.get("word") or "").strip()
                    clean_w = wt.lower().strip(".,!?\"'")
                    if any(re.search(pat, clean_w, re.IGNORECASE) for pat in keyword_patterns):
                        st = float(w.get("start") or seg.get("start") or 0.0)
                        en = float(w.get("end") or (st + 0.6))
                        matches.append((st, max(st + 0.3, en), wt))
            elif any(re.search(pat, seg_text.lower(), re.IGNORECASE) for pat in keyword_patterns):
                st = float(seg.get("start") or 0.0)
                en = float(seg.get("end") or (st + 1.5))
                matches.append((st, max(st + 0.5, en), seg_text[:40]))
    return matches


def _face_or_subject_center_at(media_analyses: list[dict[str, Any]], t_sec: float) -> tuple[float, float]:
    for m in media_analyses:
        for sc in m.get("scenes") or []:
            if float(sc.get("start_seconds", 0.0)) <= t_sec <= float(sc.get("end_seconds", 0.0)) + 0.1:
                return float(sc.get("subject_center_x", 0.5)), float(sc.get("subject_center_y", 0.45))
        if m.get("scenes"):
            return float(m["scenes"][0].get("subject_center_x", 0.5)), float(m["scenes"][0].get("subject_center_y", 0.45))
    return 0.5, 0.45


def parse_timed_and_context_edits(
    *,
    instruction: str,
    media_analyses: list[dict[str, Any]],
    total_duration: float,
    brand_profile: dict[str, Any] | None = None,
    stabilization_mode: str = "auto",
    current_playback_seconds: float | None = None,
    selected_start_seconds: float | None = None,
    selected_end_seconds: float | None = None,
) -> TimedEditDirectives:
    """
    Parse every timestamped, playback-cursor, compound, and context-based instruction clause
    into strongly typed timeline operations aligned to the source video.
    """
    out = TimedEditDirectives()
    if total_duration <= 0.15:
        return out

    accent = (brand_profile or {}).get("accent_color", "#7C3AED")
    clauses = split_instruction_clauses(instruction)

    for clause in clauses:
        low = clause.lower()
        st, en, exp_dur, is_explicit, is_rel = _extract_clause_time_bounds(
            clause=clause,
            total_duration=total_duration,
            current_playback_seconds=current_playback_seconds,
            selected_start_seconds=selected_start_seconds,
            selected_end_seconds=selected_end_seconds,
            default_span=min(2.6, max(0.8, total_duration * 0.25)),
        )

        # ---- Context-based triggers (Section 8) ----
        is_dialogue_or_event_trigger = bool(
            re.search(r"\b(?:when|whenever|while|jab)\b", low)
        )
        if is_dialogue_or_event_trigger and st is None:
            # 1) When I say "Subscribe" / Jab main subscribe bolu
            if re.search(r"\b(?:subscribe|subscription)\b", low):
                hits = _find_spoken_keyword_matches([r"\bsubscrib\w*\b"], media_analyses)
                if hits:
                    for h_st, h_en, _ in hits[:3]:
                        out.motion_graphics.append(
                            MotionGraphicOperation(
                                graphic_kind="subscribe_cta",
                                title="Subscribe",
                                items=["subscribe"],
                                start_seconds=round(max(0.0, h_st), 2),
                                end_seconds=round(min(total_duration, max(h_st + 2.2, h_en + 1.5)), 2),
                                position="bottom_right",
                                accent_color=accent,
                                animation="pop",
                            )
                        )
                    out.has_explicit_timed_ops = True
                else:
                    out.notes.append("Subscribe trigger: word 'subscribe' was not detected in speech audio.")
                continue

            # 2) Whenever I mention the price / display price text
            if re.search(r"\bprice\b|\bcost\b|\brupee|\bdollar|\bpricing\b", low):
                hits = _find_spoken_keyword_matches([r"\b(?:price|cost|rupees?|dollars?|\d+)\b"], media_analyses)
                if hits:
                    for h_st, h_en, matched_w in hits[:3]:
                        out.text_ops.append(
                            TextOverlayOperation(
                                role="product_callout",
                                text=f"Price: {matched_w}" if matched_w.isdigit() else "Special Price",
                                start_seconds=round(max(0.0, h_st), 2),
                                end_seconds=round(min(total_duration, max(h_st + 2.2, h_en + 1.4)), 2),
                                position="top_center",
                            )
                        )
                    out.has_explicit_timed_ops = True
                else:
                    out.notes.append("Price trigger: no price mention detected in dialogue.")
                continue

            # 3) Whenever I mention the product / When the product appears
            if re.search(r"\bproduct\b|\bitem\b", low):
                if re.search(r"\bmention|say\b", low):
                    hits = _find_spoken_keyword_matches([r"\bproduct\b"], media_analyses)
                    if hits:
                        p_name = (brand_profile or {}).get("name") or "Featured Product"
                        for h_st, h_en, _ in hits[:3]:
                            out.text_ops.append(
                                TextOverlayOperation(
                                    role="product_callout",
                                    text=p_name,
                                    start_seconds=round(max(0.0, h_st), 2),
                                    end_seconds=round(min(total_duration, max(h_st + 2.2, h_en + 1.4)), 2),
                                    position="bottom_third",
                                )
                            )
                        out.has_explicit_timed_ops = True
                    else:
                        out.notes.append("Product mention trigger: word 'product' was not detected in audio.")
                elif re.search(r"\b(?:appears?|dikhe|zoom|highlight)\b", low):
                    # Detect first active visual scene (prefer non-flat foreground scenes)
                    picked_sc = None
                    for m in media_analyses:
                        for sc in m.get("scenes") or []:
                            if not sc.get("is_black_frame"):
                                picked_sc = sc
                                break
                        if picked_sc:
                            break
                    if picked_sc:
                        s0 = round(max(0.2, float(picked_sc.get("start_seconds", 0.3))), 2)
                        e0 = round(min(total_duration, max(s0 + 1.5, min(float(picked_sc.get("end_seconds", total_duration)), s0 + 2.5))), 2)
                        fx = float(picked_sc.get("subject_center_x", 0.5))
                        fy = float(picked_sc.get("subject_center_y", 0.5))
                        if "highlight" in low:
                            out.motion_graphics.append(
                                MotionGraphicOperation(
                                    graphic_kind="highlight_circle",
                                    title="Product Focus",
                                    start_seconds=s0,
                                    end_seconds=e0,
                                    position="center",
                                    accent_color=accent,
                                    animation="pop",
                                )
                            )
                        else:
                            out.camera_ops.append(
                                CameraMotionOperation(
                                    effect="fast_punch_in",
                                    at_seconds=s0,
                                    duration_seconds=round(e0 - s0, 2),
                                    intensity=1.28,
                                    focus_x=fx,
                                    focus_y=fy,
                                )
                            )
                        out.has_explicit_timed_ops = True
                continue

            # 4) When I start speaking -> reduce background music / When I stop speaking -> increase music
            if re.search(r"\bspeaking\b", low) and re.search(r"\bmusic|bgm\b", low):
                has_speech = any((m.get("audio") or {}).get("speech_detected") or (m.get("transcript") or []) for m in media_analyses)
                if has_speech:
                    for m in media_analyses:
                        transcript = m.get("transcript") or []
                        if "start" in low and ("reduce" in low or "lower" in low or "softer" in low):
                            first_t = float(transcript[0]["start"]) if transcript else 0.0
                            out.audio_adjustments.append(
                                TimedAudioAdjustmentOperation(
                                    start_seconds=round(first_t, 2),
                                    end_seconds=round(total_duration, 2),
                                    action="duck_music",
                                    volume_factor=0.35,
                                )
                            )
                            out.has_explicit_timed_ops = True
                        if "stop" in low and ("increase" in low or "louder" in low or "boost" in low):
                            silences = (m.get("audio") or {}).get("silence_spans") or []
                            for sp in silences[:4]:
                                out.audio_adjustments.append(
                                    TimedAudioAdjustmentOperation(
                                        start_seconds=round(float(sp["start"]), 2),
                                        end_seconds=round(min(total_duration, float(sp["end"])), 2),
                                        action="boost_music",
                                        volume_factor=1.6,
                                    )
                                )
                            out.has_explicit_timed_ops = True
                else:
                    out.notes.append("Speech ducking trigger skipped: no speech detected.")
                continue

            # 5) When I smile -> funny effect at confidence-checked smile timestamps
            if "smile" in low or "muskura" in low:
                smiles = [float(t) for m in media_analyses for t in (m.get("smile_timestamps") or [])]
                if smiles:
                    for sm_t in smiles[:2]:
                        dur = min(1.4, max(0.5, total_duration - sm_t - 0.1))
                        if dur >= 0.4:
                            out.meme_ops.append(
                                MemeEffectOperation(
                                    effect_type="reaction_sticker",
                                    caption="SMILE!",
                                    at_seconds=round(sm_t, 2),
                                    duration_seconds=round(dur, 2),
                                )
                            )
                    out.has_explicit_timed_ops = True
                else:
                    out.notes.append("Smile effect skipped: no smile expression detected with sufficient confidence.")
                continue

            # 6) When the scene changes -> smooth transition at scene boundaries
            if "scene change" in low or "scene changes" in low:
                for m in media_analyses:
                    for sc in (m.get("scenes") or [])[1:]:
                        sc_t = float(sc.get("start_seconds") or 0.0)
                        if 0.3 < sc_t < total_duration - 0.3:
                            out.transitions.append(
                                TransitionOperation(style="cross_dissolve", duration_seconds=0.45, at_seconds=round(sc_t, 2))
                            )
                out.has_explicit_timed_ops = True
                continue

        # Must have a resolved timestamp/range to schedule a timed operation on this clause!
        if st is None or en is None:
            continue

        # ---- Explicit Timestamped Operations (Sections 5, 6, 7) ----
        # 1. Remove / Cut segment between X and Y ("Remove the video between 00:12 and 00:18", "cut from here")
        if (
            re.search(r"\b(?:remove|cut|delete|trim\s+out|hata\s*do)\b.{0,22}\b(?:video|clip|section|footage|part|from)\b|\b(?:remove|delete)\s+the\s+video\b|\bcut\s+from\s+here\b", low)
            and not re.search(r"\b(?:voice|audio|sound|music|border|silence|filler|meme)\b", low)
            and not FIRST_X_RE.search(clause)
            and not LAST_X_RE.search(clause)
        ):
            if is_explicit or HERE_MARKERS_RE.search(clause):
                cut_e = en if en > st + 0.1 else total_duration
                out.cut_ranges.append((st, min(total_duration, cut_e)))
                out.has_explicit_timed_ops = True
                continue

        # 2. Freeze frame ("Freeze the frame at 7 seconds for 2 seconds")
        if "freeze" in low:
            fdur = exp_dur or 2.0
            out.freeze_ops.append(FreezeFrameOperation(at_seconds=st, duration_seconds=min(10.0, max(0.3, fdur))))
            out.has_explicit_timed_ops = True
            continue

        # 3. Mute audio / remove voice during range ("Mute audio between 3 and 7 seconds", "Is time par meri voice hata do")
        if re.search(r"\b(?:mute|silence|remove|hata)\b.{0,25}\b(?:audio|voice|sound|awaz|awaaz)\b", low):
            out.audio_adjustments.append(
                TimedAudioAdjustmentOperation(start_seconds=st, end_seconds=en, action="mute", volume_factor=0.0)
            )
            out.has_explicit_timed_ops = True
            continue

        # 4. Pitch change during range ("Change my voice pitch from 8 to 12 seconds")
        if re.search(r"\b(?:voice|pitch)\b", low) and re.search(r"\b(?:change|deep|deeper|lower|high|higher|modify|badal)\b", low):
            semi = 3.0 if re.search(r"\b(?:high|higher|raise|patli)\b", low) else -3.0
            out.audio_adjustments.append(
                TimedAudioAdjustmentOperation(start_seconds=st, end_seconds=en, action="pitch_shift", pitch_semitones=semi)
            )
            out.has_explicit_timed_ops = True
            continue

        # 5. Slow / fast motion in range ("From 2 to 6 seconds, apply slow motion", "10 se 15 second tak slow motion karo")
        if any(k in low for k in ("slow motion", "slow-mo", "slomo", "fast motion", "speed up", "timelapse")):
            spd = 0.5 if any(k in low for k in ("slow", "slomo")) else 1.5
            out.speed_ranges.append(TimedSpeedRange(start_seconds=st, end_seconds=en, speed=spd))
            out.has_explicit_timed_ops = True
            continue

        # 6. Stabilisation in range ONLY ("Apply stabilisation only between 5 and 15 seconds")
        if re.search(r"\b(?:stabilize|stabilise|deshake|stabilisation|stabilization)\b", low):
            lvl = stabilization_mode if stabilization_mode in {"low", "medium", "high", "maximum"} else "high"
            out.stabilize_ranges.append(TimeRangeSetting(start_seconds=st, end_seconds=en, level=lvl))  # type: ignore[arg-type]
            out.has_explicit_timed_ops = True
            continue

        # 7. Brightness / exposure / color enhancement in range ("Improve brightness from 10 to 20 seconds")
        if re.search(r"\b(?:brightness|contrast|exposure|lighting|low.?light|sharpen|enhance|clarity)\b", low):
            out.video_adjustments.append(
                TimedVideoAdjustmentOperation(
                    start_seconds=st,
                    end_seconds=en,
                    brightness=0.12 if "bright" in low or "light" in low or "expos" in low else 0.04,
                    contrast=1.10,
                    low_light_boost=("bright" in low or "low" in low or "light" in low),
                    sharpen=0.45 if "sharpen" in low or "clarity" in low else 0.0,
                )
            )
            out.has_explicit_timed_ops = True
            continue

        # 8. Face blur / background replace between X and Y
        if re.search(r"\bblur\b.{0,20}\b(?:face|person)\b", low):
            fx, fy = _face_or_subject_center_at(media_analyses, (st + en) / 2.0)
            out.privacy_blurs.append(
                PrivacyBlurOperation(
                    mode="auto_faces",
                    box_x=max(0.0, min(0.75, fx - 0.14)),
                    box_y=max(0.0, min(0.75, fy - 0.16)),
                    box_w=0.28,
                    box_h=0.32,
                    start_seconds=st,
                    end_seconds=en,
                )
            )
            out.has_explicit_timed_ops = True
            continue

        if re.search(r"\breplace\b.{0,18}\bbackground\b", low):
            out.privacy_blurs.append(
                PrivacyBlurOperation(mode="background_replace", start_seconds=st, end_seconds=en)
            )
            out.has_explicit_timed_ops = True
            continue

        # 9. Subscribe & Bell CTAs at exact timestamp
        if re.search(r"\b(?:subscribe|सब्सक्राइब)\b", low):
            cta_span = exp_dur or min(2.8, max(0.8, total_duration - st))
            cta_end = min(total_duration, max(st + 0.4, st + cta_span))
            has_bell = bool(re.search(r"\b(?:bell|ghanti|घंटी)\b", low))
            out.motion_graphics.append(
                MotionGraphicOperation(
                    graphic_kind="bell_cta" if has_bell else "subscribe_cta",
                    title="Subscribe",
                    items=["subscribe", "bell"] if has_bell else ["subscribe"],
                    start_seconds=st,
                    end_seconds=cta_end,
                    position="top_right" if "top right" in low else ("bottom_right" if total_duration < 12.0 else "bottom_third"),
                    accent_color=accent,
                    animation="pop",
                )
            )
            out.has_explicit_timed_ops = True
            continue

        if re.search(r"\b(?:bell|ghanti|घंटी)\b", low) and "sound" not in low:
            cta_span = exp_dur or min(2.6, max(0.8, total_duration - st))
            cta_end = min(total_duration, max(st + 0.4, st + cta_span))
            out.motion_graphics.append(
                MotionGraphicOperation(
                    graphic_kind="bell_cta",
                    title="Notifications",
                    items=["bell"],
                    start_seconds=st,
                    end_seconds=cta_end,
                    position="bottom_right" if total_duration < 12.0 else "bottom_third",
                    accent_color=accent,
                    animation="pop",
                )
            )
            out.has_explicit_timed_ops = True
            continue

        # 10. Animated Outro / Logo at timestamp / last X seconds
        if "outro" in low or "end screen" in low:
            ch_name = (brand_profile or {}).get("name") or "AV Studio"
            out.motion_graphics.append(
                MotionGraphicOperation(
                    graphic_kind="end_screen",
                    title="Thanks for Watching!",
                    subtitle=ch_name,
                    start_seconds=st,
                    end_seconds=en,
                    position="center",
                    accent_color=accent,
                    animation="fade",
                )
            )
            out.has_explicit_timed_ops = True
            continue

        if "logo" in low:
            if brand_profile and brand_profile.get("logo_storage_key"):
                out.logo_ops.append(
                    LogoOverlayOperation(
                        asset_storage_key=brand_profile["logo_storage_key"],
                        position="top_right",
                        opacity=0.85,
                        start_seconds=st,
                        end_seconds=en,
                    )
                )
            else:
                ch_name = (brand_profile or {}).get("name") or "AV Studio"
                out.motion_graphics.append(
                    MotionGraphicOperation(
                        graphic_kind="end_screen",
                        title=ch_name,
                        subtitle="Channel Mark",
                        start_seconds=st,
                        end_seconds=en,
                        position="top_right",
                        accent_color=accent,
                        animation="fade",
                    )
                )
            out.has_explicit_timed_ops = True
            continue

        # 11. Timed Background Music ("From 15 to 20 seconds, add background music", "Last 5 second mein music add karo")
        if re.search(r"\b(?:music|bgm|song|gaana|gana)\b", low):
            mood = "cinematic"
            for mk in ("emotional", "motivational", "cinematic", "romantic", "energetic", "relaxing", "ambient", "corporate", "happy", "sad", "comedy"):
                if mk in low:
                    mood = mk
                    break
            out.music_cues.append(
                BackgroundMusicOperation(
                    source="authorized_library",
                    mood=mood,  # type: ignore[arg-type]
                    volume=0.22,
                    duck_under_speech=True,
                    start_seconds=st,
                    end_seconds=en,
                    fade_in_seconds=min(0.6, max(0.1, (en - st) * 0.15)),
                    fade_out_seconds=min(0.8, max(0.1, (en - st) * 0.20)),
                )
            )
            out.has_explicit_timed_ops = True
            continue

        # 12. Timed Transition ("at 12 seconds add a transition", "is time par transition lagao")
        if "transition" in low:
            tr_style = "cross_dissolve"
            for tok, sid in (("flash", "flash"), ("blur", "blur"), ("zoom", "zoom"), ("whip pan", "whip_pan"), ("fade", "fade"), ("glitch", "glitch")):
                if tok in low:
                    tr_style = sid
                    break
            out.transitions.append(TransitionOperation(style=tr_style, duration_seconds=0.55, at_seconds=st))  # type: ignore[arg-type]
            out.has_explicit_timed_ops = True
            continue

        # 13. Timed B-roll ("At 00:01:25, insert relevant B-roll footage")
        if re.search(r"\b(?:b-?roll|footage|image|visual)\b", low):
            kw = "technology"
            for cand_kw in ("technology", "business", "finance", "money", "travel", "mountain", "nature", "city", "office", "fitness", "food"):
                if cand_kw in low:
                    kw = cand_kw
                    break
            b_end = min(total_duration, max(st + 1.0, st + (exp_dur or 3.0)))
            out.broll_ops.append(
                BrollOverlayOperation(
                    keyword=kw,
                    media_type="video" if "footage" in low else "image",
                    start_seconds=st,
                    end_seconds=b_end,
                    mode="pip",
                    position="top_right",
                    scale_ratio=0.40,
                )
            )
            out.has_explicit_timed_ops = True
            continue

        # 14. Timed Meme / Effect ("At 8 seconds add a funny meme", "Yahan meme lagao", "Add an effect here")
        if re.search(r"\b(?:meme|funny|reaction|comedy)\b", low):
            mdur = exp_dur or min(1.8, max(0.6, en - st))
            out.meme_ops.append(
                MemeEffectOperation(
                    effect_type="reaction_sticker",
                    caption="WAIT FOR IT!",
                    at_seconds=st,
                    duration_seconds=min(4.5, max(0.4, mdur)),
                )
            )
            out.has_explicit_timed_ops = True
            continue

        if "effect" in low:
            fx, fy = _face_or_subject_center_at(media_analyses, (st + en) / 2.0)
            edur = exp_dur or max(0.8, min(3.5, en - st))
            out.camera_ops.append(
                CameraMotionOperation(
                    effect="fast_punch_in",
                    at_seconds=st,
                    duration_seconds=round(edur, 2),
                    intensity=1.24,
                    focus_x=fx,
                    focus_y=fy,
                )
            )
            out.has_explicit_timed_ops = True
            continue

        # 15. Timed Zoom ("from 7 to 10 seconds zoom into my face", "Yahan se video zoom karo")
        if "zoom" in low:
            fx, fy = _face_or_subject_center_at(media_analyses, (st + en) / 2.0)
            zdur = max(0.5, min(14.0, (en - st) if en > st + 0.3 else (exp_dur or 2.5)))
            out.camera_ops.append(
                CameraMotionOperation(
                    effect="fast_punch_in",
                    at_seconds=st,
                    duration_seconds=zdur,
                    intensity=1.26,
                    focus_x=fx,
                    focus_y=fy,
                )
            )
            out.has_explicit_timed_ops = True
            continue

        # 16. Timed Animated Text ("Add animated text at 4 seconds for 3 seconds", "Add text here")
        if "text" in low or "title" in low or "heading" in low or "caption" in low:
            q_m = re.search(r'["“]([^"”]{1,120})["”]', clause)
            txt = q_m.group(1) if q_m else ((brand_profile or {}).get("name") or "KEY POINT")
            tdur = exp_dur or max(1.5, en - st)
            out.text_ops.append(
                TextOverlayOperation(
                    role="title",
                    text=txt,
                    start_seconds=st,
                    end_seconds=min(total_duration, max(st + 0.4, st + tdur)),
                    position="top_center",
                )
            )
            out.has_explicit_timed_ops = True
            continue

    return out


def remap_time_through_clips(
    orig_t: float,
    clips: list[TrimOperation],
    freeze_ops: list[FreezeFrameOperation],
) -> float | None:
    """
    Map an original source timestamp (orig_t) onto the rendered output timeline
    accounting for any cuts (omitted ranges), speed segments, and freeze frames.
    Returns None if orig_t fell strictly inside a cut-out deleted span.
    """
    if not clips:
        return orig_t
    out_cursor = 0.0
    mapped: float | None = None
    for c in clips:
        c_span_out = (c.end_seconds - c.start_seconds) / c.speed
        if c.start_seconds - 0.02 <= orig_t <= c.end_seconds + 0.02:
            clamped = max(c.start_seconds, min(c.end_seconds, orig_t))
            mapped = out_cursor + (clamped - c.start_seconds) / c.speed
            break
        out_cursor += c_span_out

    if mapped is None:
        return None
    # Account for freeze-frame insertions earlier on the timeline
    freeze_shift = sum(f.duration_seconds for f in freeze_ops if f.at_seconds < mapped)
    return round(mapped + freeze_shift, 3)
