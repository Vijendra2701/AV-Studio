"""4.1 Command Understanding Agent — English, Hindi, Hinglish, typos, and conversational revisions."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from av_ai.agents.timeline_parser import (
    AT_TIME_RE,
    FIRST_X_RE,
    FOR_DUR_RE,
    HERE_MARKERS_RE,
    HINGLISH_RANGE_RE,
    LAST_X_RE,
    RANGE_WORD_PAT,
    split_instruction_clauses,
)
from av_ai.providers.llm_provider import LLMProviderAdapter
from av_backend.security.validation import sanitize_untrusted_text

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
HINGLISH_MARKERS = {
    "banao", "bana", "karo", "kardo", "rakho", "hatao", "hata", "lagao", "daalo",
    "chhota", "chota", "bada", "kam", "jyada", "zyada", "awaz", "aawaz", "meri",
    "mera", "isko", "iska", "pehle", "pahle", "pehla", "aakhri", "aakhiri", "aur",
    "same", "wapas", "lao", "bhari", "patli", "tezi", "dheeme", "tez", "shuru",
    "khatam", "wala", "wali", "sab", "bilkul", "sirf", "thoda", "video ko",
}


@dataclass
class ParsedCommandIntent:
    raw_instruction: str
    detected_language: str
    is_revision: bool
    revision_scope: str  # full | music_only | intro_only | color_restore | color_only | voice_only | export_only | subtitles_only
    target_platform: str | None = None
    aspect_ratio: str | None = None
    target_duration_seconds: float | None = None
    multi_clip_count: int | None = None
    creative_style: str | None = None
    color_preset: str | None = None
    restore_previous_color: bool = False
    remove_first_seconds: float | None = None
    remove_last_seconds: float | None = None
    shorten_intro_seconds: float | None = None
    remove_silence: bool = False
    remove_repeats: bool = False
    subtitles_requested: bool = False
    subtitle_style: str | None = None
    subtitle_language: str | None = None
    music_requested: bool | None = None
    music_volume_delta: str | None = None  # softer | louder | mute | none
    music_mood: str | None = None
    audio_choice: str | None = None
    track_name: str | None = None
    use_cloud_track: bool = False
    fresh_instrumental: bool = False
    music_action: str | None = None
    music_search_query: str | None = None
    specific_song_name: str | None = None
    sfx_requested: bool = False
    sfx_queries: list[str] = field(default_factory=list)
    meme_requested: bool = False
    remove_meme_at_seconds: float | None = None
    broll_requested: bool = False
    broll_keywords: list[str] = field(default_factory=list)
    preserve_duration: bool = True
    aspect_ratio_explicitly_requested: bool = False
    internet_search_enabled: bool = True
    strict_cc0_only: bool = True
    auto_select_media: bool = True
    auto_sync_media: bool = True
    audio_preference: str = "follow_command"
    voice_style: str = "none"
    editing_style: str = "auto_ai_director"
    youtube_mode: bool = False
    gaming_mode: bool = False
    gaming_style: str | None = None
    game_title: str | None = None
    generate_youtube_package: bool = False
    retention_requested: bool = False
    filler_removal_requested: bool = False
    repeat_removal_requested: bool = False
    remove_black_borders: bool = False
    subtitle_translate_to: str | None = None
    subtitle_highlight_color: str = "#FACC15"
    subtitle_important_only: bool = False
    subtitle_keywords: list[str] = field(default_factory=list)
    transition_style: str | None = None
    rotate_degrees: int = 0
    flip_horizontal: bool = False
    flip_vertical: bool = False
    frame_interpolate_fps: float | None = None
    wind_reduction: bool = False
    hum_removal: bool = False
    voice_isolation: bool = False
    logo_requested_position: str | None = None
    make_intro_interesting: bool = False
    preserve_original_voice: bool = True
    voice_modification_requested: bool = False
    restore_original_voice: bool = False
    pitch_semitones: float = 0.0
    tempo_factor: float = 1.0
    voice_clarity_boost: bool = False
    noise_reduction: bool = False
    echo_reduction: bool = False
    voice_eq_preset: str | None = None
    stabilize: bool = False
    stabilization_mode: str = "auto"  # off | auto | low | medium | high | maximum
    quality_enhancement_mode: str = "auto"  # off | auto | high | maximum
    current_playback_seconds: float | None = None
    selected_start_seconds: float | None = None
    selected_end_seconds: float | None = None
    background_blur: bool = False
    reverse_playback: bool = False
    speed_multiplier: float | None = None
    use_reference_style: bool = False
    use_brand_kit: bool = False
    export_resolution: str | None = None
    intro_hook_text: str | None = None
    cta_text: str | None = None
    extra_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_command_language(text: str) -> str:
    if DEVANAGARI_RE.search(text):
        return "hi"
    lower_words = set(re.findall(r"[a-z]+", text.lower()))
    if lower_words & HINGLISH_MARKERS or any(p in text.lower() for p in ("video ko", "same rakho", "kam karo", "hata do")):
        return "hinglish"
    return "en"


def _extract_duration_seconds(text: str) -> float | None:
    # Strip input-description ("uploaded a 9-second video"), trim offsets ("remove first 2s"),
    # and timed effect markers ("at 2 seconds", "at 5s") so they never shrink total video duration!
    scrubbed = re.sub(
        r"(?:uploaded|have|this|my|with)\s+(?:a\s+)?\d+(?:\.\d+)?\s*[-\s]?(?:second|seconds|sec|secs|s|minute|minutes|min|mins|सेकंड|मिनट)\s+(?:video|clip|footage|recording)",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"(?:remove|cut|trim|delete|skip|hata\s*do|hatao|nikal\s*do)\s+(?:the\s+)?(?:first|last|starting|ending|shuru\s*ke|pehla|pehle|aakhri|aakhiri)\s+\d+(?:\.\d+)?\s*[-\s]?(?:seconds|second|sec|secs|s|सेकंड)\b",
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"\b(?:during\s+(?:the\s+)?|in\s+(?:the\s+)?|for\s+(?:the\s+)?)(?:last|first|opening|ending|aakhri|aakhiri|shuru\s+ke)\s+\d+(?:\.\d+)?\s*[-\s]?(?:seconds|second|sec|secs|s|सेकंड)\b",
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"\b(?:for|duration(?:\s+of)?)\s+\d+(?:\.\d+)?\s*[-\s]?(?:milliseconds?|ms|minutes?|mins?|seconds?|secs?|s|सेकंड)\b",
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        RANGE_WORD_PAT,
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = HINGLISH_RANGE_RE.sub(" ", scrubbed)
    scrubbed = AT_TIME_RE.sub(" ", scrubbed)
    scrubbed = re.sub(
        r"\b(?:at|around|after|before|from|until|till)\s+\d+(?:\.\d+)?\s*[-\s]?(?:seconds|second|sec|secs|s)\b",
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )
    # English + Hinglish + Hindi digits/patterns: "30-second", "30 sec", "30 second ka", "1 minute", "45s"
    m_min = re.search(r"(\d+(?:\.\d+)?)\s*(?:minute|min|minutes|mins|मिनट)\b", scrubbed, re.IGNORECASE)
    if m_min:
        return round(float(m_min.group(1)) * 60.0, 2)
    m_sec = re.search(r"(\d+(?:\.\d+)?)\s*[-\s]?(?:second|seconds|sec|secs|s|सेकंड)\b", scrubbed, re.IGNORECASE)
    if m_sec:
        return round(float(m_sec.group(1)), 2)
    return None


def _extract_multi_clip_count(text: str) -> int | None:
    m = re.search(
        r"\b(\d+|one|two|three|four|five|six|seven|eight|ten|paanch|teen|do|chaar)\s+(?:short|shorts|reels|clips|videos|शॉर्ट्स|वीडियो)\b",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None
    word_map = {"one": 1, "two": 2, "do": 2, "three": 3, "teen": 3, "four": 4, "chaar": 4, "five": 5, "paanch": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10}
    raw = m.group(1).lower()
    val = word_map.get(raw) or (int(raw) if raw.isdigit() else None)
    if val and 1 < val <= 10:
        return val
    return None


class CommandUnderstandingAgent:
    """Parses multilingual natural-language commands into structured editing requirements."""

    def __init__(self) -> None:
        self.llm = LLMProviderAdapter()

    async def parse(
        self,
        instruction: str,
        has_existing_plan: bool = False,
        explicit_platform: str | None = None,
        explicit_aspect_ratio: str | None = None,
        internet_search_enabled: bool = True,
        strict_cc0_only: bool = True,
        auto_select_media: bool = True,
        preserve_original_voice_default: bool = True,
        auto_sync_media: bool = True,
        audio_preference: str | None = None,
        explicit_editing_style: str | None = None,
        generate_youtube_package: bool = False,
        stabilization_mode: str = "auto",
        quality_enhancement_mode: str = "auto",
        current_playback_seconds: float | None = None,
        selected_start_seconds: float | None = None,
        selected_end_seconds: float | None = None,
    ) -> ParsedCommandIntent:
        safe_text = sanitize_untrusted_text(instruction, max_length=3500)
        low = safe_text.lower()
        lang = detect_command_language(safe_text)

        valid_stab = {"off", "auto", "low", "medium", "high", "maximum"}
        valid_qual = {"off", "auto", "high", "maximum"}
        norm_stab = stabilization_mode.strip().lower() if stabilization_mode else "auto"
        norm_qual = quality_enhancement_mode.strip().lower() if quality_enhancement_mode else "auto"
        if norm_stab not in valid_stab:
            norm_stab = "auto"
        if norm_qual not in valid_qual:
            norm_qual = "auto"

        # Explicit natural-language mode overrides beat UI selector defaults
        if re.search(r"\b(?:no|disable|turn\s+off|without)\s+(?:video\s+)?stabili[sz]ation\b|\bstabili[sz]ation\s+off\b", low):
            norm_stab = "off"
        elif re.search(r"\bmax(?:imum)?\s+(?:video\s+)?stabili[sz]ation\b", low):
            norm_stab = "maximum"
        elif re.search(r"\bhigh\s+(?:video\s+)?stabili[sz]ation\b", low):
            norm_stab = "high"
        elif re.search(r"\bmedium\s+(?:video\s+)?stabili[sz]ation\b", low):
            norm_stab = "medium"
        elif re.search(r"\b(?:low|light)\s+(?:video\s+)?stabili[sz]ation\b", low):
            norm_stab = "low"

        if re.search(r"\b(?:no|disable|turn\s+off|without)\s+(?:video\s+)?(?:quality\s+)?enhancement\b|\bquality\s+(?:enhancement\s+)?off\b", low):
            norm_qual = "off"
        elif re.search(r"\bmax(?:imum)?\s+(?:video\s+)?quality\b", low):
            norm_qual = "maximum"
        elif re.search(r"\b(?:high\s+(?:video\s+)?quality|improve\s+(?:the\s+)?(?:video\s+)?quality|enhance\s+(?:video\s+)?quality)\b", low):
            norm_qual = "high"

        intent = ParsedCommandIntent(
            raw_instruction=safe_text,
            detected_language=lang,
            is_revision=has_existing_plan,
            revision_scope="full",
            target_platform=explicit_platform,
            aspect_ratio=explicit_aspect_ratio,
            editing_style=explicit_editing_style or "auto_ai_director",
            generate_youtube_package=generate_youtube_package,
            internet_search_enabled=internet_search_enabled and not any(
                k in low for k in ("offline only", "do not search internet", "no internet")
            ),
            strict_cc0_only=strict_cc0_only,
            auto_select_media=auto_select_media,
            auto_sync_media=auto_sync_media,
            preserve_original_voice=preserve_original_voice_default,
            audio_preference=audio_preference or "follow_command",
            stabilization_mode=norm_stab,
            quality_enhancement_mode=norm_qual,
            current_playback_seconds=current_playback_seconds,
            selected_start_seconds=selected_start_seconds,
            selected_end_seconds=selected_end_seconds,
        )

        raw_clauses = split_instruction_clauses(safe_text)
        def _is_scoped_clause(cl: str) -> bool:
            c_low = cl.lower()
            return bool(
                re.search(RANGE_WORD_PAT, c_low, re.IGNORECASE)
                or HINGLISH_RANGE_RE.search(c_low)
                or AT_TIME_RE.search(c_low)
                or LAST_X_RE.search(c_low)
                or FIRST_X_RE.search(c_low)
                or HERE_MARKERS_RE.search(c_low)
                or re.search(r"\b(?:when|whenever|while|jab)\b", c_low)
            )
        unscoped_clauses = [
            re.sub(r"\s+", " ", c.lower().replace("’", "'").replace("vocie", "voice").replace("chanage", "change"))
            for c in raw_clauses
            if not _is_scoped_clause(c)
        ]
        def _unscoped_has(pattern: str) -> bool:
            return any(re.search(pattern, uc, re.IGNORECASE) for uc in unscoped_clauses)

        # Platform & Aspect Ratio (preserve "original" unless aspect ratio or vertical/widescreen platform explicitly requested)
        explicit_ar = re.search(r"\b(9:16|16:9|1:1|4:5|4:3|21:9)\b", low)
        if explicit_ar:
            intent.aspect_ratio = explicit_ar.group(1)
            intent.aspect_ratio_explicitly_requested = True
        elif any(k in low for k in ("reel", "reell", "instagram reel", "insta reel", "shorts", "youtube short", "whatsapp status", "vertical", "portrait")):
            if "short" in low:
                intent.target_platform = intent.target_platform or "youtube_shorts"
            elif "whatsapp" in low:
                intent.target_platform = intent.target_platform or "whatsapp_status"
            else:
                intent.target_platform = intent.target_platform or "instagram_reel"
            if intent.aspect_ratio in {None, "original"}:
                intent.aspect_ratio = "9:16"
            intent.aspect_ratio_explicitly_requested = True
        elif any(k in low for k in ("instagram feed", "4:5")):
            intent.target_platform = intent.target_platform or "instagram_feed"
            intent.aspect_ratio = "4:5"
            intent.aspect_ratio_explicitly_requested = True
        elif any(k in low for k in ("square", "1:1")):
            intent.aspect_ratio = "1:1"
            intent.aspect_ratio_explicitly_requested = True
        elif any(k in low for k in ("landscape", "widescreen")):
            intent.aspect_ratio = "16:9"
            intent.aspect_ratio_explicitly_requested = True
        elif any(k in low for k in ("youtube", "yt video", "podcast", "corporate")):
            intent.target_platform = intent.target_platform or "youtube_video"
            if intent.aspect_ratio is None:
                intent.aspect_ratio = "16:9"

        # Duration & multi-clip
        intent.target_duration_seconds = _extract_duration_seconds(safe_text)
        intent.multi_clip_count = _extract_multi_clip_count(safe_text)
        intent.preserve_duration = (
            intent.target_duration_seconds is None
            and (intent.multi_clip_count or 1) <= 1
        )

        # Trimming specific start/end removals
        m_rm_first = re.search(
            r"(?:remove|cut|delete|trim|hata\s*do|hatao|nikal\s*do)\s+(?:the\s+)?(?:first|starting|shuru\s*ke|pehla|pehle)\s+(\d+(?:\.\d+)?)\s*(?:seconds|second|sec|s|सेकंड)?",
            low,
        )
        if m_rm_first:
            intent.remove_first_seconds = float(m_rm_first.group(1))
        m_rm_last = re.search(
            r"(?:remove|cut|delete|trim|hata\s*do|hatao)\s+(?:the\s+)?(?:last|ending|aakhri|aakhiri)\s+(\d+(?:\.\d+)?)\s*(?:seconds|second|sec|s|सेकंड)?",
            low,
        )
        if m_rm_last:
            intent.remove_last_seconds = float(m_rm_last.group(1))

        if any(k in low for k in ("intro shorter", "introduction shorter", "shorter intro", "intro chhota", "intro chota", "trim intro", "remove the intro", "remove intro")):
            intent.shorten_intro_seconds = 3.0 if "remove" in low else 2.0
            intent.revision_scope = "intro_only"

        if re.search(r"first\s+\d+\s*(?:seconds|s)\s+(?:more\s+)?interesting", low):
            intent.make_intro_interesting = True
            intent.retention_requested = True

        # Editing style, YouTube mode & color
        if intent.editing_style == "auto_ai_director":
            for style_pats, sid in (
                (("luxury ad", "luxury"), "luxury_ad"),
                (("tech review", "gadget", "unboxing"), "tech_review"),
                (("product review",), "product_review"),
                (("podcast",), "podcast"),
                (("interview",), "interview"),
                (("documentary",), "documentary"),
                (("tutorial", "screen recording", "step by step"), "tutorial"),
                (("educational", "lecture"), "educational"),
                (("talking head",), "talking_head"),
                (("gaming", "gameplay", "bgmi", "pubg", "free fire", "valorant", "minecraft", "gta", "walkthrough", "frag montage", "esports"), "gaming"),
                (("travel vlog",), "travel_vlog"),
                (("daily vlog", "vlog"), "daily_vlog"),
                (("real estate", "property"), "real_estate"),
                (("business", "finance"), "business_finance"),
                (("food", "cooking", "recipe"), "food_cooking"),
                (("fitness", "workout"), "fitness"),
                (("fashion",), "fashion"),
                (("wedding",), "wedding"),
                (("motivational",), "motivational"),
                (("storytelling",), "storytelling"),
                (("news",), "news"),
                (("funny", "comedy", "meme"), "funny_meme"),
                (("minimal",), "minimal_professional"),
                (("professional youtube",), "professional_youtube"),
            ):
                if any(p in low for p in style_pats):
                    intent.editing_style = sid
                    break

        if "youtube" in low and "short" not in low:
            intent.youtube_mode = True
            intent.generate_youtube_package = True
        if intent.editing_style in {"professional_youtube", "educational", "documentary", "talking_head", "podcast", "interview", "gaming", "travel_vlog", "daily_vlog", "tech_review", "product_review", "storytelling", "tutorial", "real_estate", "business_finance"}:
            intent.youtube_mode = True
        if intent.editing_style == "gaming" or any(
            k in low for k in ("bgmi", "pubg", "free fire", "valorant", "minecraft", "gta", "gameplay", "gaming", "headshot", "clutch", "walkthrough", "montage")
        ):
            intent.gaming_mode = True
            intent.generate_youtube_package = True
            for g_phrase, g_sid in (
                (("funny gaming", "comedy gaming", "gaming meme"), "funny_gaming"),
                (("cinematic gaming", "cinematic gameplay"), "cinematic_gaming"),
                (("competitive gaming", "ranked", "esports", "tournament"), "competitive_gaming"),
                (("gaming highlight", "top plays"), "gaming_highlights"),
                (("horror gaming", "horror game", "scary game"), "horror_gaming"),
                (("walkthrough", "playthrough"), "gaming_walkthrough"),
                (("montage", "fragmovie"), "gaming_montage"),
                (("story based", "story-based", "story mode"), "story_based_gaming"),
                (("gaming commentary",), "gaming_commentary"),
                (("professional gameplay", "pro gameplay"), "professional_gameplay"),
            ):
                if any(gp in low for gp in g_phrase):
                    intent.gaming_style = g_sid
                    break
            for g_tok, g_lbl in (
                ("bgmi", "BGMI"), ("pubg", "BGMI"), ("free fire", "Free Fire"),
                ("valorant", "Valorant"), ("minecraft", "Minecraft"), ("gta", "GTA"),
                ("forza", "Racing"), ("need for speed", "Racing"), ("horror", "Horror"),
            ):
                if g_tok in low:
                    intent.game_title = g_lbl
                    break

        if any(k in low for k in ("cinematic", "cinamtic", "film", "movie", "सिनेमैटिक")):
            intent.creative_style = "premium_cinematic"
            intent.color_preset = "dark_cinematic" if "dark" in low else ("film_look" if "film look" in low else "cinematic_warm")
        elif "teal and orange" in low:
            intent.color_preset = "teal_orange"
        elif "bright youtube" in low:
            intent.color_preset = "bright_youtube"
        elif "luxury" in low:
            intent.color_preset = "luxury"
        elif "moody" in low:
            intent.color_preset = "moody"
        elif "documentary" in low:
            intent.color_preset = "documentary"
        elif "wedding" in low:
            intent.color_preset = "wedding"
        elif "natural" in low and "col" in low:
            intent.color_preset = "natural"
        elif "warm" in low and "col" in low:
            intent.color_preset = "warm"
        elif any(k in low for k in ("product", "ad ", "advertisement", "commercial", "promo", "brand")):
            intent.creative_style = "product_commercial"
            intent.color_preset = "product_ad"
        elif any(k in low for k in ("corporate", "professional", "business", "recruitment")):
            intent.creative_style = "clean_corporate"
            intent.color_preset = "professional_corporate"
        elif any(k in low for k in ("vintage", "retro")):
            intent.color_preset = "vintage_film"
        elif any(k in low for k in ("black and white", "black & white", "monochrome", "b&w")):
            intent.color_preset = "black_and_white"
        elif any(k in low for k in ("cool", "blue tone")):
            intent.color_preset = "cinematic_cool"

        if any(k in low for k in ("restore previous col", "restore the previous col", "previous color", "previous colour", "purana color")):
            intent.restore_previous_color = True
            intent.revision_scope = "color_restore"

        # Transitions
        for tok, tid in (
            ("dip to black", "dip_to_black"), ("dip to white", "dip_to_white"),
            ("whip pan", "whip_pan"), ("light leak", "light_leak"), ("film burn", "film_burn"),
            ("motion blur", "motion_blur"), ("j-cut", "j_cut"), ("j cut", "j_cut"),
            ("l-cut", "l_cut"), ("l cut", "l_cut"), ("glitch", "glitch"), ("spin", "spin"),
            ("flash", "flash"), ("swipe", "swipe"), ("match cut", "match_cut"),
            ("jump cut", "jump_cut"), ("cross dissolve", "cross_dissolve"), ("smooth zoom", "smooth_zoom"),
        ):
            if tok in low:
                intent.transition_style = tid
                break

        # Subtitles / Captions
        if any(k in low for k in ("subtitle", "subtitl", "caption", "captions", "सबटाइटल", "कैप्शन")):
            intent.subtitles_requested = True
            if has_existing_plan and any(p in low for p in ("only the subtitle", "only subtitle", "only caption", "change the subtitle")):
                intent.revision_scope = "subtitles_only"
            if "only during important" in low or "important statement" in low:
                intent.subtitle_important_only = True
                intent.subtitle_style = "important_only"
            elif "emoji" in low:
                intent.subtitle_style = "emoji_captions"
            elif "youtube short" in low or "shorts caption" in low:
                intent.subtitle_style = "youtube_shorts"
            elif "documentary" in low:
                intent.subtitle_style = "documentary"
            elif "minimal" in low:
                intent.subtitle_style = "minimal_cinema"
            elif "karaoke" in low or "word" in low:
                intent.subtitle_style = "karaoke_highlight"
            else:
                intent.subtitle_style = "clean_modern"
            for cname, chex in (("yellow", "#FACC15"), ("violet", "#A78BFA"), ("cyan", "#22D3EE"), ("green", "#4ADE80"), ("red", "#F87171")):
                if cname in low:
                    intent.subtitle_highlight_color = chex
                    break
            if "translate" in low and "hindi" in low:
                intent.subtitle_translate_to = "hi"
            if "hindi" in low or DEVANAGARI_RE.search(safe_text):
                intent.subtitle_language = "hi"
            elif "hinglish" in low:
                intent.subtitle_language = "hinglish"
            else:
                intent.subtitle_language = "auto"

        # Music & Volume (avoid turning timed BGM requests like "from 15 to 20 seconds add music" into whole-video music)
        if _unscoped_has(r"\b(?:music|bgm|background song)\b|गाना|म्यूजिक"):
            intent.music_requested = True
            if any(k in low for k in ("softer", "lower", "quieter", "reduce", "kam", "slow", "dheeme", "soft")):
                intent.music_volume_delta = "softer"
            elif any(k in low for k in ("louder", "increase", "higher", "zyada", "jyada", "tez")):
                intent.music_volume_delta = "louder"
            elif any(k in low for k in ("remove music", "no music", "mute music", "music hata")):
                intent.music_volume_delta = "mute"
                intent.music_requested = False

        if any(k in low for k in ("keep everything", "only background music", "only the background music", "only music", "sirf music")):
            if has_existing_plan:
                intent.revision_scope = "music_only"

        # Voice Preservation & Explicit Voice Commands (Section 6)
        if any(k in low for k in ("restore my original voice", "restore original voice", "original voice wapas", "meri original voice same", "original voice same rakho", "original awaz", "keep my voice same")):
            if any(k in low for k in ("restore", "wapas", "undo voice")):
                intent.restore_original_voice = True
                intent.voice_modification_requested = False
                intent.preserve_original_voice = True
                intent.revision_scope = "voice_only"
            else:
                intent.preserve_original_voice = True
                intent.voice_modification_requested = False

        if any(k in low for k in ("deeper voice", "voice deeper", "awaz bhari", "aawaz bhari", "reduce my voice pitch", "lower pitch")):
            intent.voice_modification_requested = True
            intent.pitch_semitones = -3.0
        elif any(k in low for k in ("increase my voice pitch", "higher pitch", "awaz patli")):
            intent.voice_modification_requested = True
            intent.pitch_semitones = 3.0

        if any(k in low for k in ("voice clarity", "clarity", "voice sound professional", "awaz saaf", "clear voice")):
            intent.voice_clarity_boost = True
            intent.voice_eq_preset = "broadcast_pro"
        if any(k in low for k in ("voice softer", "softer voice")):
            intent.voice_eq_preset = "soft_warm"
        if any(k in low for k in ("more energetic", "energetic voice")):
            intent.voice_eq_preset = "energetic_bright"
        if any(k in low for k in ("intro", "outro")) and any(k in low for k in ("youtube", "add", "style", "opening", "closing")):
            if not intent.intro_hook_text:
                intent.intro_hook_text = "Welcome!"
        if "thumbnail" in low:
            intent.generate_youtube_package = True
        if re.search(r"\b(?:background noise|remove noise|noise hata|denoise audio)\b", low):
            intent.noise_reduction = True
        if re.search(r"\b(?:remove|reduce|clean|fix|hata)\b.{0,22}\bwind\b|\bwind\s+(?:noise|reduction)\b", low):
            intent.wind_reduction = True
        if re.search(r"\b(?:hum|humming|buzz|buzzing|electrical\s+noise)\b", low):
            intent.hum_removal = True
        if re.search(r"\b(?:isolate\s+voice|voice\s+isolation)\b", low):
            intent.voice_isolation = True
        if re.search(r"\b(?:remove|reduce|fix)\s+echo\b|\becho\s+reduction\b", low):
            intent.echo_reduction = True

        # Video enhancements & editing ops (strict word boundaries — never truncate unintentionally!)
        explicit_no_cut = any(
            k in low
            for k in (
                "without cutting",
                "without trimming",
                "do not cut",
                "don't cut",
                "keep complete",
                "keep the complete",
                "keep original duration",
                "keep full video",
                "without shortening",
                "only change my voice",
                "change only my voice",
                "keep everything else same",
                "keep everything else the same",
            )
        )
        if explicit_no_cut:
            intent.preserve_duration = True
            intent.target_duration_seconds = None
            intent.remove_silence = False
            intent.filler_removal_requested = False
            intent.repeat_removal_requested = False
            intent.remove_first_seconds = None
            intent.remove_last_seconds = None
        else:
            if re.search(r"\b(?:remove|cut|trim|hatao?|delete)\b.{0,25}\b(?:silence|pauses|dead air)\b|\bsilence hata\b", low):
                intent.remove_silence = True
                intent.preserve_duration = False
            if re.search(r"\b(?:remove|cut|clean|trim|delete|hatao?)\b.{0,30}\b(?:filler(?:\s+words?)?|ums?|uhs?|ahs?|hesitations?|mistakes?)\b|\bremove\s+filler\b", low):
                intent.filler_removal_requested = True
                intent.preserve_duration = False
            if re.search(r"\b(?:remove|cut|delete)\b.{0,25}\b(?:repeated\s+sentences?|repeated\s+scenes?|duplicate\s+scenes?)\b", low):
                intent.repeat_removal_requested = True
                intent.remove_repeats = True
                intent.preserve_duration = False
            if intent.remove_first_seconds or intent.remove_last_seconds or intent.shorten_intro_seconds:
                intent.preserve_duration = False

        if any(k in low for k in ("black border", "remove border", "black bars")):
            intent.remove_black_borders = True
        if any(k in low for k in ("retention", "engaging", "interesting", "hook", "pattern interrupt")):
            intent.retention_requested = True
        if "rotate 90" in low:
            intent.rotate_degrees = 90
        elif "rotate 180" in low:
            intent.rotate_degrees = 180
        elif "rotate 270" in low:
            intent.rotate_degrees = 270
        if "flip horizontal" in low or "mirror" in low:
            intent.flip_horizontal = True
        if "flip vertical" in low:
            intent.flip_vertical = True
        if "60 fps" in low or "60fps" in low or "smooth frame" in low:
            intent.frame_interpolate_fps = 60.0
        if _unscoped_has(r"\b(?:stabilize|stabilise|deshake|remove\s+shake|fix\s+shak[ey]|stabili[sz]ation)\b") and intent.stabilization_mode != "off":
            intent.stabilize = True
        if _unscoped_has(r"\b(?:background\s+blur|blur\s+background|portrait\s+blur)\b"):
            intent.background_blur = True
        if re.search(r"\breverse\s+(?:video|clip|playback)\b|\bplay\s+in\s+reverse\b", low):
            intent.reverse_playback = True
        if _unscoped_has(r"\b(?:slow\s+motion|slow-mo|slomo)\b"):
            intent.speed_multiplier = 0.5
            intent.preserve_duration = False
        elif _unscoped_has(r"\b(?:fast\s+motion|timelapse|speed\s+up)\b"):
            intent.speed_multiplier = 1.5
            intent.preserve_duration = False
        if any(k in low for k in ("reference", "similar style", "same pacing")):
            intent.use_reference_style = True
        if any(k in low for k in ("brand", "logo", "brand colors", "brand colours")):
            intent.use_brand_kit = True
            if "top-right" in low or "top right" in low:
                intent.logo_requested_position = "top_right"
            elif "top-left" in low or "top left" in low:
                intent.logo_requested_position = "top_left"

        # Export resolution commands ("Export this in 4K")
        if "4k" in low or "2160" in low:
            intent.export_resolution = "4k"
            if has_existing_plan and len(low.split()) <= 10 and "export" in low:
                intent.revision_scope = "export_only"
        elif "1440" in low:
            intent.export_resolution = "1440p"
        elif "720" in low:
            intent.export_resolution = "720p"

        # Optional open-source LLM refinement (never overrides explicit voice-preservation safety!)
        llm_data = await self.llm.extract_json_intent(
            system_prompt=(
                "You are AV Studio Command Understanding Agent. Extract JSON fields: "
                "creative_style, target_duration_seconds, subtitles_requested, music_mood, "
                "intro_hook_text, cta_text. Never alter voice unless explicitly commanded."
            ),
            user_prompt=safe_text,
        )
        if isinstance(llm_data, dict):
            if not intent.creative_style and isinstance(llm_data.get("creative_style"), str):
                intent.creative_style = llm_data["creative_style"][:48]
            if not intent.music_mood and isinstance(llm_data.get("music_mood"), str):
                intent.music_mood = llm_data["music_mood"][:32]
            if isinstance(llm_data.get("intro_hook_text"), str) and llm_data["intro_hook_text"].strip():
                intent.intro_hook_text = sanitize_untrusted_text(llm_data["intro_hook_text"], 120)
            if isinstance(llm_data.get("cta_text"), str) and llm_data["cta_text"].strip():
                intent.cta_text = sanitize_untrusted_text(llm_data["cta_text"], 120)

        # An explicit UI selection wins over ambiguous or conflicting prose.
        choice = re.search(
            r"audio choice:\s*(original|deeper|higher|mute|song|change_voice|replace_with_music|add_background_music|remove_original_audio|female_style|male_style|cartoon|robotic|narrator_pro|narrator_documentary|narrator_funny)\s*(?:\(short clip highlight #\d+\))?\s*$",
            low,
        )
        words = re.sub(r"\s+", " ", low.replace("’", "'").replace("vocie", "voice").replace("chanage", "change"))
        pref_map = {
            "keep_original": "original",
            "change_voice": "deeper",
            "replace_with_music": "song",
            "remove_original_audio": "mute",
        }
        if audio_preference and audio_preference in pref_map and not choice:
            intent.audio_choice = pref_map[audio_preference]
        elif audio_preference == "add_background_music" and not choice:
            intent.music_requested = True
            intent.music_action = "add"

        voice_preset_hit = None
        for preset_tok, preset_id in (
            ("female", "female_style"),
            ("girl voice", "female_style"),
            ("male voice", "male_style"),
            ("man voice", "male_style"),
            ("cartoon", "cartoon"),
            ("robotic", "robotic"),
            ("robot voice", "robotic"),
            ("documentary narrator", "narrator_documentary"),
            ("funny narrator", "narrator_funny"),
            ("professional narrator", "narrator_pro"),
        ):
            if preset_tok in words and any(w in words for w in ("voice", "narrator", "awaz", "awaaz", "style")):
                voice_preset_hit = preset_id
                break

        has_add_music_with_removal = bool(
            re.search(r"(?:remove|hata|mute).{0,35}(?:voice|audio|sound|awaz|awaaz)", words)
            and re.search(r"(?:add|play|use|put|lagao|laga do|replace).{0,35}(?:music|song|bgm|track|gana|gaana)", words)
        )

        if choice:
            raw_choice = choice[1]
            if raw_choice in {"female_style", "male_style", "cartoon", "robotic", "narrator_pro", "narrator_documentary", "narrator_funny"}:
                intent.voice_style = raw_choice
                intent.audio_choice = "deeper"
            elif raw_choice == "add_background_music":
                intent.music_requested = True
                intent.music_action = "add"
            else:
                intent.audio_choice = {
                    "change_voice": "deeper",
                    "replace_with_music": "song",
                    "remove_original_audio": "mute",
                }.get(raw_choice, raw_choice)
        elif re.search(r"(?:do not|don't|dont|never) (?:change|alter|replace|mute|remove|lower|raise).{0,26}(?:voice|audio|sound|song|music)|(?:keep|preserve|restore|retain).{0,20}(?:voice|original audio|original sound)|voice same|voice mat bad|voice change mat|awaz change mat|awaz mat bad|आवाज़ मत बदल", words) or intent.restore_original_voice:
            intent.audio_choice = "original"
        elif has_add_music_with_removal or re.search(r"\breplace\b(?! (?:the )?(?:background )?(?:song|music|track)).{0,65}\b(song|music|track|audio file|mp3)\b|(?:voice|audio|sound).{0,35}(?:instead|ki jagah|replace).{0,20}(?:song|music|gana|gaana)|(?:song|music) instead of .{0,15}(?:voice|audio)|(?:remove|mute).{0,25}(?:voice|audio).{0,30}(?:song|music)|(?:आवाज|आवाज़).{0,18}गाना", words):
            intent.audio_choice = "song"
        elif _unscoped_has(r"\b(?:mute|silence|remove) (?:the |my |original |video )*(?:voice|audio|sound|video)\b|^mute$|(?:voice|awaz|awaaz|audio) (?:hata|mute|band)|आवा[जज़]+़? हट"):
            intent.audio_choice = "mute"
        elif voice_preset_hit:
            intent.voice_style = voice_preset_hit
            intent.audio_choice = "higher" if voice_preset_hit in {"female_style", "cartoon", "narrator_funny"} else "deeper"
        elif _unscoped_has(r"(?:higher|raise|higher pitched|high pitch|lighter).{0,20}voice|voice.{0,16}(?:higher|high pitch)|(?:awaaz|awaz) patli|आवाज़ पतली") or (intent.pitch_semitones > 0 and _unscoped_has(r"pitch")):
            intent.audio_choice = "higher"
            intent.voice_style = "higher"
        elif _unscoped_has(r"\b(?:change|lower|deepen|deep|deeper|modify|alter) (?:the |my |this |video.s |original |real |video |of |pitch )*voice\b|(?:voice|awaz|awaaz|aawaz) (?:ko |ka |thodi |thoda |sound |more |mujhe )*(?:badal|badl|change|deep|lower|bhari)|आवा[जज़]+़?.{0,12}बदल") or (intent.pitch_semitones < 0 and _unscoped_has(r"pitch")):
            intent.audio_choice = "deeper"
            intent.voice_style = "deeper"

        if intent.audio_choice:
            intent.restore_original_voice = intent.audio_choice == "original"
            intent.voice_modification_requested = not intent.restore_original_voice
            intent.preserve_original_voice = intent.restore_original_voice
            if intent.voice_style == "female_style":
                intent.pitch_semitones = 4.5
            elif intent.voice_style == "male_style":
                intent.pitch_semitones = -3.5
            elif intent.voice_style == "cartoon":
                intent.pitch_semitones = 6.0
            elif intent.voice_style == "robotic":
                intent.pitch_semitones = -1.5
            else:
                intent.pitch_semitones = {"higher": 3.0, "deeper": -3.0}.get(intent.audio_choice, 0.0)

        # Song names are matched against project uploads OR checked cleanly against internet search.
        # Streaming links are always rejected for copyright protection.
        music_words = re.sub(r"audio choice:.*$", "", words).strip()
        named = re.search(r'["“]([^"”]{1,180})["”]', music_words)
        file_name = re.search(r'(?<![\w.])([\w.-]+\.(?:mp3|wav|m4a|flac|ogg|aac))\b', music_words)
        cloud = re.search(r"\b(?:latest|last|cloud|generated|library) (?:cloud |generated )?(?:track|music|song|instrumental)\b", music_words)
        mentions_music = re.search(r"\b(?:song|music|bgm|track|instrumental|gaana|gana)\b|गाना|म्यूजिक|संगीत", music_words)

        all_moods = (
            "romantic", "emotional", "sad", "happy", "motivational", "cinematic",
            "comedy", "suspense", "horror", "wedding", "travel", "luxury",
            "corporate", "devotional", "peaceful", "meditation", "gaming",
            "action", "festival", "documentary", "vlog", "ambient", "energetic", "relaxing",
        )
        for mood in all_moods:
            if re.search(rf"\b{mood}\b", music_words):
                intent.music_mood = mood if mood in {"cinematic", "corporate", "ambient", "emotional", "energetic", "relaxing", "romantic", "sad", "happy", "motivational", "comedy"} else "cinematic"
                intent.music_search_query = f"{mood} instrumental"
                break

        # Detect specific named/non-existent/commercial song query vs generic mood request
        nonexistent_hit = re.search(
            r"(?:song|track|music)\s+(?:that\s+)?(?:does\s+not|doesn't)\s+exist|non[-\s]?existent\s+(?:song|track|music)",
            music_words,
        )
        specific_named_hit = re.search(
            r"(?:find|search|add|play)\s+(?:the\s+)?song\s+[\"']?([a-z0-9\s-]{3,80})[\"']?\s+by\s+[a-z0-9\s-]{2,60}",
            music_words,
        )

        has_unscoped_music_word = _unscoped_has(r"\b(?:song|music|bgm|track|instrumental|gaana|gana)\b|गाना|म्यूजिक|संगीत") or bool(file_name or cloud or named)
        if mentions_music or file_name or re.search(r"youtube\.com|youtu\.be|spotify\.com", music_words):
            if re.search(r"\b(?:mute|remove|stop|delete|no|without|(?:do not|don't|dont|never) (?:add|play|use)) (?:the |a |any |background |added )*(?:song|music|bgm|track)\b|(?:music|song|gana) hata|गाना हट|(?:music|song|gana) mat lagao", music_words):
                intent.music_action = "remove"
                intent.music_volume_delta = "mute"
                intent.music_requested = False
            elif not re.search(r"\b(?:do not|don't|dont|never) (?:add|use|replace|change|play)\b|mat lagao", music_words):
                if re.search(r"https?://|youtube\.com|youtu\.be|spotify\.com", music_words):
                    raise ValueError("Attach a song you have permission to use. Streaming links are not audio files.")
                if named and re.search(r'(?:song|music|track|bgm|use|add|play|with)\s*(?:named |called )?["“]', music_words):
                    if re.search(r'\.(?:mp3|wav|m4a|flac|ogg|aac)$', named[1], re.IGNORECASE):
                        intent.track_name = named[1]
                    elif re.search(r"\b(?:find|search|called|named)\b", music_words):
                        intent.specific_song_name = named[1]
                    else:
                        intent.track_name = named[1]
                elif file_name:
                    intent.track_name = file_name[1]
                elif nonexistent_hit:
                    intent.specific_song_name = safe_text[:120]
                elif specific_named_hit:
                    intent.specific_song_name = specific_named_hit.group(1).strip()

                intent.use_cloud_track = bool(cloud and not intent.track_name)
                intent.fresh_instrumental = bool(re.search(r"\b(?:generate|compose|create|new instrumental)\b", music_words) and not intent.track_name and not cloud)
                if not choice and intent.audio_choice != "original" and re.search(r"\breplace\b.{0,25}(?:voice|audio|sound)\b.{0,15}\bwith\b|\binstead of (?:the |my )?(?:voice|audio|sound)", music_words) and not re.search(r"replace (?:the )?(?:background )?(?:song|music|track)", music_words):
                    intent.audio_choice = "song"
                    intent.voice_modification_requested = True
                    intent.preserve_original_voice = False
                    intent.restore_original_voice = False
                if intent.audio_choice == "song" or (
                    has_unscoped_music_word
                    and (
                        intent.track_name
                        or intent.specific_song_name
                        or cloud
                        or intent.fresh_instrumental
                        or re.search(r"\b(?:add|play|use|put|mix|include|insert|generate|compose|find|search|dhundo|lagao|laga do|daalo|dalo)\b|गाना लग|संगीत डाल", music_words)
                    )
                ):
                    intent.music_action = "add"
                    intent.music_requested = True
                elif intent.music_volume_delta in {"softer", "louder"} and has_existing_plan:
                    intent.revision_scope = "music_only"

        # SFX & Environmental Sound Extraction
        for sfx_pat, q_label in (
            (r"\brain\b|\brainfall\b|\bbaarish\b", "rain sound effect"),
            (r"\bthunder\b|\bstorm\b", "thunder sound effect"),
            (r"\bwind\b|\bhawa\b", "wind ambient sound"),
            (r"\bocean\b|\bsea waves\b", "ocean waves ambient"),
            (r"\bapplause\b|\bclapping\b|\bcheering\b", "applause sound effect"),
            (r"\bwhoosh\b|\bswoosh\b", "whoosh transition"),
            (r"\bshutter\b|\bcamera click\b", "camera shutter"),
            (r"\btyping\b|\bkeyboard\b", "keyboard typing"),
            (r"\b(?:notification|bell) (?:bell )?(?:sound|sfx|audio)\b", "notification bell"),
            (r"\bheartbeat\b", "heartbeat sound"),
            (r"\bbass impact\b|\bcinematic impact\b|\bdramatic hit\b", "bass impact"),
            (r"\brisers?\b|\bsuspense\b", "suspense riser"),
            (r"\brecord scratch\b", "record scratch"),
            (r"\btraffic\b", "traffic street sound"),
            (r"\bfootstep", "footsteps sound"),
            (r"\breaction sound|\bfunny sound|\bsound effect|\bsfx\b", "cartoon pop boing"),
        ):
            if re.search(sfx_pat, words):
                intent.sfx_requested = True
                if q_label not in intent.sfx_queries:
                    intent.sfx_queries.append(q_label)

        # Meme & Comedy Extraction (including conversational meme removal)
        rm_meme = re.search(r"(?:remove|delete)\s+(?:the\s+)?meme\s+(?:at\s+)?(\d+(?:\.\d+)?)\s*(?:s|sec|seconds)?", words)
        if rm_meme and has_existing_plan:
            intent.remove_meme_at_seconds = float(rm_meme.group(1))
            intent.revision_scope = "meme_remove"
        elif re.search(r"\b(meme|memes|funny|comedy|joke|laugh|lol|reaction clip|hilarious|mazak|hasna)\b", words):
            intent.meme_requested = True
            if "reaction sound" in words or not intent.sfx_queries:
                intent.sfx_requested = True
                if "cartoon pop boing" not in intent.sfx_queries:
                    intent.sfx_queries.append("cartoon pop boing")

        # Speech-Matched B-Roll & Visuals Extraction
        if re.search(r"\b(b-?roll|more b-?roll|relevant image|relevant visual|images? according|matching my speech|background footage|cinematic background footage|stock footage|internet resource|visual explanation)\b", words):
            intent.broll_requested = True
            for topic in ("money", "finance", "technology", "business", "travel", "process", "mountain", "mountains", "ocean", "nature", "city", "forest", "office", "fitness", "food", "sunset"):
                if re.search(rf"\b{topic}\b", words) and topic not in intent.broll_keywords:
                    intent.broll_keywords.append(topic)

        from av_ai.agents.youtube_director import requested
        if requested(low, "subtitles?|captions?|कैप्शन") is False:
            intent.subtitles_requested = False
        if requested(low, "memes?|comedy|funny") is False:
            intent.meme_requested = False
            if intent.editing_style == "funny_meme":
                intent.editing_style = "auto_ai_director"
            intent.sfx_queries = [q for q in intent.sfx_queries if q != "cartoon pop boing"]
            intent.sfx_requested = bool(intent.sfx_queries)
        if requested(low, "b-?roll|stock footage") is False:
            intent.broll_requested = False
            intent.broll_keywords = []
        if requested(low, "sfx|sound effects?") is False:
            intent.sfx_requested = False
            intent.sfx_queries = []
        if requested(low, "zoom|retention") is False:
            intent.retention_requested = False
        if requested(low, "music|songs?|gaana") is False and not re.search(r"remove (the )?(original|existing|old) (music|song).*(add|replace)", low):
            intent.music_requested = False
            intent.music_action = "remove"
            intent.music_volume_delta = "mute"
        if requested(low, "intro") is not True:
            intent.intro_hook_text = None
        if requested(low, "colou?rs?|grading") is False or re.search(r"keep (?:the )?original colou?rs?", low):
            intent.color_preset = "none"
        return intent
