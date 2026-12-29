"""4.5 Editing Planner Agent — Highlight selection, structured plan generation, and conversational revision diffing."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from av_ai.agents.broll_agent import extract_broll_cues
from av_ai.agents.command_understanding import ParsedCommandIntent
from av_ai.agents.creative_director import CreativeDirection, resolve_dimensions
from av_ai.agents.meme_agent import plan_meme_operations
from av_ai.agents.retention_agent import plan_retention_edits
from av_ai.agents.sound_effect_agent import plan_sound_effect_operations
from av_ai.agents.youtube_director import build_youtube_structure, requested
from av_audio.analysis.audio_analyzer import compute_clean_speech_spans, detect_filler_and_repeat_spans
from av_audio.voice_preservation.guard import enforce_voice_preservation
from av_backend.schemas.editing_plan import (
    BackgroundMusicOperation,
    BrollOverlayOperation,
    CameraMotionOperation,
    ColorGradeOperation,
    EditingPlanSchema,
    ExportSpec,
    GenerateSubtitlesOperation,
    KeyframeAnimationOperation,
    LogoOverlayOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    PrivacyBlurOperation,
    SoundEffectOperation,
    TextOverlayOperation,
    TransformOperation,
    TransitionOperation,
    TrimOperation,
    VideoEnhancementOperation,
    VoicePreservationPolicy,
)
from av_backend.security.validation import sanitize_filename


def _select_highlight_clips(
    media_items: list[dict[str, Any]],
    intent: ParsedCommandIntent,
    direction: CreativeDirection,
) -> list[TrimOperation]:
    """Select optimal non-black, non-duplicate highlight segments matching target duration."""
    clips: list[TrimOperation] = []
    target_total = intent.target_duration_seconds
    speed = intent.speed_multiplier or 1.0

    # Handle images and videos cleanly
    video_items = [m for m in media_items if m["media_type"] == "video"]
    image_items = [m for m in media_items if m["media_type"] == "image"]

    if not video_items and image_items:
        per_img_dur = max(2.5, (target_total or (len(image_items) * 3.5)) / max(1, len(image_items)))
        for img in image_items:
            clips.append(TrimOperation(source_id=img["id"], start_seconds=0.0, end_seconds=round(per_img_dur, 2)))
        return clips

    # Highlight clip selection with multi-clip offset & filler/silence trimming
    clip_slot_m = re.search(r"#(\d+)\)\s*$", intent.raw_instruction)
    clip_slot_idx = max(0, int(clip_slot_m.group(1)) - 1) if clip_slot_m else 0

    candidates: list[tuple[float, str, float, float]] = []
    for item in video_items:
        dur = float(item.get("duration_seconds") or 0.0)
        if dur <= 0.2:
            continue
        start_floor = min(max(0.0, intent.remove_first_seconds or 0.0), max(0.0, dur - 0.5))
        end_ceil = max(start_floor + 0.4, dur - (intent.remove_last_seconds or 0.0))

        analysis = item.get("analysis_json") or {}
        if intent.remove_silence or intent.filler_removal_requested or intent.repeat_removal_requested:
            audio_diag = analysis.get("audio") or {}
            filler_info = detect_filler_and_repeat_spans(analysis.get("transcript") or [])
            cuts: list[dict[str, Any]] = []
            if intent.filler_removal_requested:
                cuts.extend(filler_info["filler_spans"])
            if intent.repeat_removal_requested:
                cuts.extend(filler_info["repeat_spans"])
            silence_list = (audio_diag.get("silence_spans") or []) if intent.remove_silence else []
            spans = compute_clean_speech_spans(
                dur,
                silence_list,
                cut_spans=cuts,
                min_keep_dur=0.55,
            )
            kept_total = sum(max(0.0, min(end_ceil, b) - max(start_floor, a)) for a, b in spans)
            # Guard: never allow false silence triggers on quiet/ambient tracks to chop >55% of source footage
            if kept_total >= max(0.8, (end_ceil - start_floor) * 0.45):
                added = False
                for sp_s, sp_e in spans:
                    s0 = max(start_floor, sp_s)
                    s1 = min(end_ceil, sp_e)
                    if s1 - s0 >= 0.45:
                        candidates.append((0.9, item["id"], round(s0, 3), round(s1, 3)))
                        added = True
                if added:
                    continue

        scenes = analysis.get("scenes", [])
        if scenes and len(scenes) > 1 and (target_total or clip_slot_idx > 0):
            non_dup_spans: list[tuple[float, str, float, float]] = []
            non_black_spans: list[tuple[float, str, float, float]] = []
            for sc in scenes:
                if sc.get("is_black_frame"):
                    continue
                s0 = max(start_floor, float(sc.get("start_seconds", 0.0)))
                s1 = min(end_ceil, float(sc.get("end_seconds", dur)))
                if s1 - s0 >= 0.8:
                    entry = (float(sc.get("highlight_score", 0.5)), item["id"], round(s0, 3), round(s1, 3))
                    non_black_spans.append(entry)
                    if not sc.get("is_duplicate"):
                        non_dup_spans.append(entry)
            non_dup_total = sum(c[3] - c[2] for c in non_dup_spans)
            needed_span = min(end_ceil - start_floor, (target_total or 0.0) * speed)
            if non_dup_spans and (not target_total or non_dup_total + 0.1 >= needed_span):
                candidates.extend(non_dup_spans)
            elif non_black_spans:
                candidates.extend(non_black_spans)
            else:
                candidates.append((0.8, item["id"], round(start_floor, 3), round(end_ceil, 3)))
        else:
            candidates.append((0.8, item["id"], round(start_floor, 3), round(end_ceil, 3)))

    if not candidates and video_items:
        first = video_items[0]
        d = max(1.0, float(first.get("duration_seconds") or 5.0))
        candidates.append((0.5, first["id"], 0.0, d))

    # Multi-clip deduplication: advance start window cleanly when generating multiple Shorts
    if clip_slot_idx > 0 and len(candidates) > 1:
        shifted = candidates[clip_slot_idx % len(candidates) :] + candidates[: clip_slot_idx % len(candidates)]
        candidates = shifted
    elif clip_slot_idx > 0 and len(candidates) == 1 and candidates[0][3] - candidates[0][2] >= 3.0:
        sc, sid, s0, s1 = candidates[0]
        span = s1 - s0
        seg_len = min(span * 0.45, target_total or span * 0.45)
        offset = min(span - seg_len, clip_slot_idx * seg_len * 0.8)
        candidates = [(sc, sid, round(s0 + offset, 3), round(min(s1, s0 + offset + seg_len), 3))]

    # Rank scenes by highlight score, then preserve chronological order for selected clips
    if target_total and len(candidates) > 1:
        ranked = sorted(candidates, key=lambda c: c[0], reverse=True)
        chosen: list[tuple[str, float, float]] = []
        accum = 0.0
        for _, sid, s0, s1 in ranked:
            if accum >= target_total:
                break
            take = min(s1 - s0, (target_total - accum) * speed)
            if take >= 0.6:
                chosen.append((sid, s0, round(s0 + take, 3)))
                accum += take / speed
        # Sort back by source order & start time
        id_order = {m["id"]: idx for idx, m in enumerate(video_items)}
        chosen.sort(key=lambda x: (id_order.get(x[0], 0), x[1]))
        for sid, s0, s1 in chosen:
            clips.append(TrimOperation(source_id=sid, start_seconds=s0, end_seconds=s1, speed=speed, reverse=intent.reverse_playback))
    else:
        for _, sid, s0, s1 in candidates:
            if target_total:
                s1 = min(s1, s0 + target_total * speed)
            if s1 > s0 + 0.3:
                clips.append(TrimOperation(source_id=sid, start_seconds=s0, end_seconds=round(s1, 3), speed=speed, reverse=intent.reverse_playback))

    # Append images as B-roll/outro slides if mixed media provided
    for img in image_items[:4]:
        clips.append(TrimOperation(source_id=img["id"], start_seconds=0.0, end_seconds=3.0))

    return clips


def _pick_track(intent, media):
    tracks = [item for item in media if item["media_type"] == "audio"]
    cloud = [item for item in media if item["media_type"] == "cloud_music"]
    internet = [item for item in media if item["media_type"] == "internet_music"]
    if intent.track_name:
        key = sanitize_filename(intent.track_name).casefold()
        matches = [item for item in tracks if key in (
            item.get("original_filename", "").casefold(), Path(item.get("original_filename", "")).stem.casefold())]
        if not matches:
            raise ValueError("Song not found. Attach the audio file, then use its filename in quotes.")
        return matches[-1]
    if intent.use_cloud_track:
        if not cloud:
            raise ValueError("Generate a track in AI Media Studio > Music first.")
        return cloud[-1]
    if intent.fresh_instrumental:
        return None
    if internet:
        return internet[-1]
    if tracks:
        return tracks[-1]
    return cloud[-1] if cloud else None


def _track_source_type(track: dict[str, Any]) -> str:
    mtype = track.get("media_type")
    if mtype == "cloud_music":
        return "generated_music"
    if mtype == "internet_music":
        return "internet_verified"
    return "uploaded_audio"


def build_editing_plan(
    project_id: str,
    intent: ParsedCommandIntent,
    direction: CreativeDirection,
    media_items: list[dict[str, Any]],
    brand_profile: dict[str, Any] | None = None,
    prior_plan: EditingPlanSchema | None = None,
    ancestor_plan: EditingPlanSchema | None = None,
) -> tuple[EditingPlanSchema, str]:
    """
    Create a new EditingPlanSchema OR incrementally patch prior_plan for conversational revisions.
    Returns (validated_plan, human_change_summary).
    """
    plan, summary = _base_plan(project_id, intent, direction, media_items, brand_profile, prior_plan, ancestor_plan)
    choice = intent.audio_choice
    if intent.music_action == "remove":
        plan.operations = [op for op in plan.operations if not isinstance(op, BackgroundMusicOperation)]
        if plan.voice_policy.source_audio == "replace":
            plan.voice_policy.source_audio = "mute"
        summary = "Removed music."
    track = None
    if choice != "mute" and (intent.music_action == "add" or choice == "song"):
        track = _pick_track(intent, media_items)
    if intent.music_action == "add" and choice not in {"mute", "song"}:
        plan.operations = [op for op in plan.operations if not isinstance(op, BackgroundMusicOperation)]
        plan.operations.append(BackgroundMusicOperation(
            source=_track_source_type(track) if track else "authorized_library",
            source_id=track["id"] if track else None,
            external_asset_id=track.get("external_asset_id") if track else None,
            licence_record_id=track.get("licence_record_id") if track else None,
            search_query=intent.music_search_query,
            mood=direction.music_mood if direction.music_mood in {"cinematic", "corporate", "ambient", "emotional", "energetic", "relaxing", "romantic", "sad", "happy", "motivational", "comedy"} else "cinematic",
            volume=direction.music_volume,
        ))
        if plan.voice_policy.source_audio != "include":
            plan.voice_policy = VoicePreservationPolicy()
        if "music" not in plan.requested_operations_tags:
            plan.requested_operations_tags.append("music")
        summary = "Mixed the selected track under the source audio." if track else "Added an original instrumental backing track."

    # Add autonomous SFX / B-roll / Meme operations requested in the command
    total_dur = sum((t.end_seconds - t.start_seconds) / t.speed for t in plan.operations if isinstance(t, TrimOperation)) or 5.0
    analyses = [m.get("analysis_json") or {} for m in media_items]
    text = intent.raw_instruction.lower()
    if prior_plan and intent.is_revision:
        sub = requested(text, "subscribe|subscription|सब्सक्राइब")
        bell = requested(text, r"bell(?! (?:sound|sfx|audio))|ghanti|घंटी")
        if sub is not None or bell is not None:
            old = [o for o in plan.operations if getattr(o, "graphic_kind", "") in {"subscribe_cta","bell_cta"}]
            keep = {item for o in old for item in o.items}
            plan.operations = [o for o in plan.operations if o not in old]
            for key, value in (("subscribe",sub),("bell",bell)):
                if value is False:
                    keep.discard(key)
                if value is True:
                    keep.add(key)
            if keep:
                import copy
                updated = copy.copy(intent)
                updated.raw_instruction = " ".join(sorted(keep))
                timing = re.search(r"(?:at|after)\s+\d+(?:\.\d+)?\s*s", text)
                if timing:
                    updated.raw_instruction += " " + timing[0]
                elif old:
                    updated.raw_instruction += f" at {old[0].start_seconds}s"
                if "top right" in text:
                    updated.raw_instruction += " top right"
                plan.operations.extend(build_youtube_structure(intent=updated, media_analyses=analyses, total_duration=total_dur).graphics)
    sfx_ops = plan_sound_effect_operations(intent, total_dur)
    meme_ops, meme_sfx = plan_meme_operations(intent, analyses, total_dur)
    broll_ops = extract_broll_cues(intent, analyses, total_dur) if intent.broll_requested or intent.broll_keywords else []

    if sfx_ops or meme_sfx:
        plan.operations = [op for op in plan.operations if not isinstance(op, SoundEffectOperation)]
        plan.operations.extend(sfx_ops)
        plan.operations.extend(meme_sfx)
        if "sfx" not in plan.requested_operations_tags:
            plan.requested_operations_tags.append("sfx")
    if meme_ops:
        plan.operations = [op for op in plan.operations if not isinstance(op, MemeEffectOperation)]
        plan.operations.extend(meme_ops)
        if "meme" not in plan.requested_operations_tags:
            plan.requested_operations_tags.append("meme")
    if broll_ops:
        plan.operations = [op for op in plan.operations if not isinstance(op, BrollOverlayOperation)]
        plan.operations.extend(broll_ops)
        if "broll" not in plan.requested_operations_tags:
            plan.requested_operations_tags.append("broll")

    if not choice:
        return enforce_voice_preservation(plan), summary

    # Rebuild audio from the immutable inputs, even on an incremental revision.
    was_replaced = prior_plan is not None and prior_plan.voice_policy.source_audio == "replace"
    if choice in {"mute", "song"} or (was_replaced and intent.music_action != "add"):
        plan.operations = [op for op in plan.operations if not isinstance(op, BackgroundMusicOperation)]
    policy = plan.voice_policy
    policy.source_audio = {"mute": "mute", "song": "replace"}.get(choice, "include")
    policy.restore_original_voice = choice == "original"
    policy.voice_modification_requested = choice != "original"
    policy.pitch_semitones = intent.pitch_semitones
    policy.voice_style = intent.voice_style if choice != "original" else "none"
    policy.tempo_factor = 1.0
    if choice == "song":
        if not track:
            raise ValueError("Attach a song with the Audio button to replace the original soundtrack.")
        plan.operations.append(BackgroundMusicOperation(
            source=_track_source_type(track),
            source_id=track["id"],
            external_asset_id=track.get("external_asset_id"),
            licence_record_id=track.get("licence_record_id"),
            volume=1.0,
            duck_under_speech=False, fade_in_seconds=0, fade_out_seconds=0))
        if "music_replace" not in plan.requested_operations_tags:
            plan.requested_operations_tags.append("music_replace")
    elif choice in {"deeper", "higher"} and "voice_change" not in plan.requested_operations_tags:
        plan.requested_operations_tags.append("voice_change")
    message = {
        "original": "Restored original audio.",
        "mute": "Muted the entire soundtrack.",
        "song": "Replaced original audio with the selected track.",
        "deeper": "Transformed voice pitch/style (lower/custom)." if intent.voice_style in {"none", "deeper"} else f"Applied {intent.voice_style.replace('_', ' ')} voice style.",
        "higher": "Raised vocal pitch (+3 semitones) / bright vocal style.",
    }[choice]
    return enforce_voice_preservation(plan), message


def _base_plan(project_id, intent, direction, media_items, brand_profile, prior_plan, ancestor_plan):
    # Conversational Incremental Revision Path (preserves unaffected edits!)
    if prior_plan is not None and intent.is_revision:
        plan = prior_plan.model_copy(deep=True)
        plan.instruction = intent.raw_instruction
        plan.detected_language = intent.detected_language

        if intent.revision_scope == "music_only":
            found_music = False
            for op in plan.operations:
                if isinstance(op, BackgroundMusicOperation):
                    found_music = True
                    if intent.music_volume_delta == "softer":
                        op.volume = round(max(0.04, op.volume * 0.5), 3)
                    elif intent.music_volume_delta == "louder":
                        op.volume = round(min(0.65, max(0.22, op.volume * 1.6)), 3)
                    elif intent.music_volume_delta == "mute":
                        op.volume = 0.0
            if intent.music_volume_delta == "mute":
                plan.operations = [op for op in plan.operations if not isinstance(op, BackgroundMusicOperation)]
                summary = "Removed background music while preserving all video, voice, and subtitle edits."
            elif not found_music and intent.music_requested:
                plan.operations.append(BackgroundMusicOperation(mood=direction.music_mood, volume=direction.music_volume))
                summary = "Added background music while keeping all existing video edits unchanged."
            else:
                summary = "Adjusted background music volume only; video timeline, color, and original voice remain unchanged."
            return enforce_voice_preservation(plan), summary

        if intent.revision_scope == "intro_only":
            for op in plan.operations:
                if isinstance(op, TrimOperation):
                    span = op.end_seconds - op.start_seconds
                    if span > 3.0:
                        cut = min(intent.shorten_intro_seconds or 2.0, span - 1.5)
                        op.start_seconds = round(op.start_seconds + cut, 3)
                    break
            for op in plan.operations:
                if isinstance(op, TextOverlayOperation) and op.role in {"intro_hook", "title"}:
                    op.end_seconds = max(op.start_seconds + 1.0, op.end_seconds - 1.5)
            return enforce_voice_preservation(plan), "Shortened opening introduction while preserving the rest of the edit."

        if intent.revision_scope == "color_restore" and ancestor_plan is not None:
            prior_colors = [op for op in ancestor_plan.operations if isinstance(op, ColorGradeOperation)]
            plan.operations = [op for op in plan.operations if not isinstance(op, ColorGradeOperation)]
            plan.operations.extend(prior_colors)
            return enforce_voice_preservation(plan), "Restored previous color grading settings."

        if intent.revision_scope == "export_only" and intent.export_resolution:
            plan.resolution = resolve_dimensions(plan.aspect_ratio, intent.export_resolution)
            return enforce_voice_preservation(plan), f"Prepared existing approved edit for {intent.export_resolution.upper()} rendering."

        if intent.revision_scope == "voice_only" and intent.restore_original_voice:
            plan.voice_policy.restore_original_voice = True
            plan.voice_policy.voice_modification_requested = False
            return enforce_voice_preservation(plan), "Restored unmodified original speaker audio."

        # General revision on top of prior plan (e.g. pitch adjustment, subtitles added, noise removal)
        if intent.voice_modification_requested:
            plan.voice_policy.voice_modification_requested = True
            plan.voice_policy.restore_original_voice = False
            if abs(intent.pitch_semitones) > 0.01:
                plan.voice_policy.pitch_semitones = intent.pitch_semitones
            if abs(intent.tempo_factor - 1.0) > 0.01:
                plan.voice_policy.tempo_factor = intent.tempo_factor
        if intent.revision_scope == "meme_remove" and intent.remove_meme_at_seconds is not None:
            t_rm = intent.remove_meme_at_seconds
            plan.operations = [
                op for op in plan.operations
                if not (isinstance(op, MemeEffectOperation) and abs(op.at_seconds - t_rm) <= 3.0)
                and not (isinstance(op, SoundEffectOperation) and abs(op.start_seconds - t_rm) <= 3.0)
            ]
            return enforce_voice_preservation(plan), f"Removed meme effect around {t_rm:.1f}s while keeping all other edits unchanged."

        if intent.revision_scope == "subtitles_only":
            plan.operations = [op for op in plan.operations if not isinstance(op, GenerateSubtitlesOperation)]
            plan.operations.append(
                GenerateSubtitlesOperation(
                    language=intent.subtitle_language or "auto",
                    translate_to=intent.subtitle_translate_to,
                    style=direction.subtitle_style if direction.subtitle_style in {"clean_modern", "karaoke_highlight", "word_pop", "minimal_cinema", "brand", "documentary", "youtube_shorts", "emoji_captions", "important_only"} else "clean_modern",
                    highlight_color=intent.subtitle_highlight_color,
                    important_keywords=intent.subtitle_keywords,
                )
            )
            return enforce_voice_preservation(plan), "Updated subtitles while keeping video, audio, and effects unchanged."

        if intent.voice_clarity_boost:
            plan.voice_policy.voice_clarity_boost = True
            plan.voice_policy.eq_preset = intent.voice_eq_preset or "broadcast_pro"
        if intent.noise_reduction:
            plan.voice_policy.noise_reduction = True
        if intent.wind_reduction:
            plan.voice_policy.wind_reduction = True
        if intent.hum_removal:
            plan.voice_policy.hum_removal = True
        if intent.voice_isolation:
            plan.voice_policy.voice_isolation = True
        if intent.echo_reduction:
            plan.voice_policy.echo_reduction = True
        if intent.make_intro_interesting:
            plan.operations.append(
                CameraMotionOperation(effect="fast_punch_in", at_seconds=1.2, duration_seconds=2.2, intensity=1.22)
            )
        if intent.logo_requested_position and brand_profile and brand_profile.get("logo_storage_key"):
            plan.operations = [op for op in plan.operations if not isinstance(op, LogoOverlayOperation)]
            plan.operations.append(
                LogoOverlayOperation(
                    asset_storage_key=brand_profile["logo_storage_key"],
                    position=intent.logo_requested_position,  # type: ignore[arg-type]
                    opacity=float(brand_profile.get("watermark_opacity", 0.85)),
                )
            )
        if intent.subtitles_requested and not any(isinstance(op, GenerateSubtitlesOperation) for op in plan.operations):
            plan.operations.append(
                GenerateSubtitlesOperation(
                    language=intent.subtitle_language or "auto",
                    translate_to=intent.subtitle_translate_to,
                    style=direction.subtitle_style if direction.subtitle_style in {"clean_modern", "karaoke_highlight", "word_pop", "minimal_cinema", "brand", "documentary", "youtube_shorts", "emoji_captions", "important_only"} else "clean_modern",
                    highlight_color=intent.subtitle_highlight_color,
                    important_keywords=intent.subtitle_keywords,
                )
            )
        if intent.color_preset:
            plan.operations = [op for op in plan.operations if not isinstance(op, ColorGradeOperation)]
            plan.operations.append(ColorGradeOperation(preset=intent.color_preset))
        if intent.remove_first_seconds:
            for op in plan.operations:
                if isinstance(op, TrimOperation):
                    op.start_seconds = round(min(op.end_seconds - 0.5, op.start_seconds + intent.remove_first_seconds), 3)
                    break
        return enforce_voice_preservation(plan), "Updated existing editing plan based on conversational instructions."

    # Fresh Autonomous Editing Plan Construction
    res_label = intent.export_resolution or "1080p"
    max_src_w = max((m.get("width") or 0 for m in media_items), default=1080)
    max_src_h = max((m.get("height") or 0 for m in media_items), default=1920)
    resolution = resolve_dimensions(direction.aspect_ratio, res_label, max_src_w, max_src_h)

    if max_src_w and resolution.width > max_src_w:
        resolution.upscale_method = "lanczos"

    clips = _select_highlight_clips(media_items, intent, direction)
    operations: list[Any] = list(clips)
    total_est = sum((c.end_seconds - c.start_seconds) / c.speed for c in clips) or 5.0
    analyses = [m.get("analysis_json") or {} for m in media_items]

    if direction.smart_reframe or direction.stabilize or intent.rotate_degrees or intent.flip_horizontal or intent.flip_vertical or intent.remove_black_borders:
        operations.append(
            TransformOperation(
                rotate_degrees=intent.rotate_degrees if intent.rotate_degrees in {0, 90, 180, 270} else 0,
                flip_horizontal=intent.flip_horizontal,
                flip_vertical=intent.flip_vertical,
                smart_reframe_face_track=direction.smart_reframe,
                stabilize=direction.stabilize,
                remove_black_borders=intent.remove_black_borders,
            )
        )

    if len(clips) > 1:
        for idx in range(len(clips) - 1):
            operations.append(
                TransitionOperation(
                    style=direction.transition_style,
                    duration_seconds=direction.transition_duration,
                    between_clip_index=idx,
                )
            )

    if direction.denoise_video or direction.low_light_boost or intent.background_blur or intent.frame_interpolate_fps:
        operations.append(
            VideoEnhancementOperation(
                denoise=direction.denoise_video,
                sharpen=0.35 if direction.denoise_video else 0.0,
                low_light_boost=direction.low_light_boost,
                background_blur=intent.background_blur,
                frame_interpolate_fps=intent.frame_interpolate_fps,
            )
        )

    if direction.color_preset != "none":
        operations.append(ColorGradeOperation(preset=direction.color_preset))

    if any(m["media_type"] == "image" for m in media_items):
        operations.append(KeyframeAnimationOperation(effect="ken_burns_zoom_in"))

    if direction.use_subtitles:
        brand_accent = intent.subtitle_highlight_color or (brand_profile or {}).get("accent_color", "#FACC15")
        brand_font = (brand_profile or {}).get("font_family", "Noto Sans")
        operations.append(
            GenerateSubtitlesOperation(
                language=intent.subtitle_language or "auto",
                translate_to=intent.subtitle_translate_to,
                style=direction.subtitle_style if direction.subtitle_style in {"clean_modern", "karaoke_highlight", "word_pop", "minimal_cinema", "brand", "documentary", "youtube_shorts", "emoji_captions", "important_only"} else "clean_modern",
                font_family=brand_font,
                highlight_color=brand_accent,
                important_keywords=intent.subtitle_keywords,
                include_speaker_labels=(direction.editing_style in {"podcast", "interview"}),
            )
        )

    # YouTube Structure + Engagement + Chapters
    style_prof = direction.style_profile
    is_yt = bool(intent.youtube_mode or (style_prof and style_prof.enable_youtube_structure))
    yt_struct = build_youtube_structure(
        intent=intent,
        media_analyses=analyses,
        total_duration=total_est,
        brand_profile=brand_profile,
        youtube_mode=is_yt,
    )
    operations.extend(yt_struct.graphics)

    # AI Audience Retention Editing
    if style_prof and intent.retention_requested:
        ret_cams, ret_mgs, ret_sfx = plan_retention_edits(
            style=style_prof,
            media_analyses=analyses,
            total_duration=total_est,
            accent_color=(brand_profile or {}).get("accent_color", "#7C3AED"),
            explicit_retention=intent.retention_requested,
        )
        operations.extend(ret_cams)
        operations.extend(ret_mgs)
        operations.extend(ret_sfx)

    if intent.intro_hook_text:
        operations.append(
            TextOverlayOperation(
                role="intro_hook",
                text=intent.intro_hook_text,
                start_seconds=0.2,
                end_seconds=3.0,
                position="top_center",
            )
        )
    if intent.cta_text or (brand_profile and brand_profile.get("tagline") and requested(intent.raw_instruction, "tagline")):
        cta = intent.cta_text or brand_profile["tagline"]
        if total_est > 4.0:
            operations.append(
                TextOverlayOperation(
                    role="cta",
                    text=str(cta)[:120],
                    start_seconds=max(0.5, total_est - 3.2),
                    end_seconds=total_est - 0.2,
                    position="bottom_third",
                    background_color=(brand_profile or {}).get("secondary_color", "#09090BCC"),
                )
            )

    if brand_profile and brand_profile.get("logo_storage_key") and (brand_profile.get("watermark_enabled") or intent.logo_requested_position):
        operations.append(
            LogoOverlayOperation(
                asset_storage_key=brand_profile["logo_storage_key"],
                position=intent.logo_requested_position or brand_profile.get("watermark_position", "top_right"),  # type: ignore[arg-type]
                opacity=float(brand_profile.get("watermark_opacity", 0.75)),
            )
        )

    # Music: attach uploaded audio track or authorized procedural/library track if music requested or cinematic reel
    uploaded_audio = [m for m in media_items if m["media_type"] == "audio"]
    if uploaded_audio and intent.music_volume_delta != "mute":
        operations.append(
            BackgroundMusicOperation(
                source="uploaded_audio",
                source_id=uploaded_audio[0]["id"],
                mood=direction.music_mood if direction.music_mood in {"cinematic", "corporate", "ambient", "emotional", "energetic", "relaxing", "romantic", "sad", "happy", "motivational", "comedy"} else "cinematic",
                volume=direction.music_volume,
                duck_under_speech=True,
            )
        )
    elif intent.music_requested and intent.music_volume_delta != "mute":
        operations.append(
            BackgroundMusicOperation(
                source="authorized_library",
                mood=direction.music_mood if direction.music_mood in {"cinematic", "corporate", "ambient", "emotional", "energetic", "relaxing", "romantic", "sad", "happy", "motivational", "comedy"} else "cinematic",
                volume=direction.music_volume,
                duck_under_speech=True,
            )
        )

    voice_policy = VoicePreservationPolicy(
        preserve_original_voice=not intent.voice_modification_requested or intent.preserve_original_voice,
        voice_modification_requested=intent.voice_modification_requested,
        restore_original_voice=intent.restore_original_voice,
        pitch_semitones=intent.pitch_semitones,
        tempo_factor=intent.tempo_factor,
        voice_clarity_boost=intent.voice_clarity_boost,
        noise_reduction=intent.noise_reduction,
        wind_reduction=intent.wind_reduction,
        hum_removal=intent.hum_removal,
        voice_isolation=intent.voice_isolation,
        echo_reduction=intent.echo_reduction,
        eq_preset=intent.voice_eq_preset or "none",
        voice_style=intent.voice_style if intent.voice_style in {"none", "deeper", "higher", "female_style", "male_style", "cartoon", "robotic", "narrator_pro", "narrator_documentary", "narrator_funny"} else "none",
    )

    tr_count = sum(1 for op in operations if isinstance(op, TransitionOperation))
    tr_overlap = tr_count * (direction.transition_duration if tr_count else 0.0)
    expected_dur = round(max(0.5, total_est - min(total_est * 0.35, tr_overlap)), 3)

    plan = EditingPlanSchema(
        project_id=project_id,
        instruction=intent.raw_instruction,
        detected_language=intent.detected_language,
        creative_style=direction.creative_style,
        editing_style=direction.editing_style,
        target_platform=direction.target_platform,
        target_duration_seconds=intent.target_duration_seconds,
        expected_duration_seconds=expected_dur,
        preserve_duration=bool(getattr(intent, "preserve_duration", True)),
        aspect_ratio=direction.aspect_ratio if direction.aspect_ratio in {"9:16", "16:9", "1:1", "4:5", "4:3", "21:9", "original", "custom"} else "original",
        resolution=resolution,
        preserve_original_media=True,
        preserve_original_voice=True,
        internet_search_enabled=intent.internet_search_enabled,
        strict_cc0_only=intent.strict_cc0_only,
        auto_select_media=intent.auto_select_media,
        auto_sync_media=intent.auto_sync_media,
        youtube_mode=is_yt,
        filler_removal_enabled=intent.filler_removal_requested,
        retention_applied=intent.retention_requested,
        chapters=yt_struct.chapters,
        voice_policy=voice_policy,
        operations=operations,
        export=ExportSpec(),
    )
    return enforce_voice_preservation(plan), f"Created {direction.editing_style} {direction.aspect_ratio} edit plan."
