"""4.1 Command Understanding Agent — English, Hindi, Hinglish, typos, and conversational revisions."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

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
    # English + Hinglish + Hindi digits/patterns: "30-second", "30 sec", "30 second ka", "1 minute", "45s"
    m_min = re.search(r"(\d+(?:\.\d+)?)\s*(?:minute|min|minutes|mins|मिनट)\b", text, re.IGNORECASE)
    if m_min:
        return round(float(m_min.group(1)) * 60.0, 2)
    m_sec = re.search(r"(\d+(?:\.\d+)?)\s*[-\s]?(?:second|seconds|sec|secs|s|सेकंड)\b", text, re.IGNORECASE)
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
    ) -> ParsedCommandIntent:
        safe_text = sanitize_untrusted_text(instruction, max_length=3500)
        low = safe_text.lower()
        lang = detect_command_language(safe_text)

        intent = ParsedCommandIntent(
            raw_instruction=safe_text,
            detected_language=lang,
            is_revision=has_existing_plan,
            revision_scope="full",
            target_platform=explicit_platform,
            aspect_ratio=explicit_aspect_ratio,
        )

        # Platform & Aspect Ratio (with typo resilience)
        if any(k in low for k in ("reel", "reell", "instagram reel", "insta reel", "shorts", "youtube short", "whatsapp status")):
            if "short" in low:
                intent.target_platform = intent.target_platform or "youtube_shorts"
            elif "whatsapp" in low:
                intent.target_platform = intent.target_platform or "whatsapp_status"
            else:
                intent.target_platform = intent.target_platform or "instagram_reel"
            intent.aspect_ratio = intent.aspect_ratio or "9:16"
        elif any(k in low for k in ("youtube", "yt video", "landscape", "podcast", "corporate")):
            intent.target_platform = intent.target_platform or "youtube_video"
            intent.aspect_ratio = intent.aspect_ratio or "16:9"
        elif any(k in low for k in ("instagram feed", "4:5")):
            intent.target_platform = intent.target_platform or "instagram_feed"
            intent.aspect_ratio = intent.aspect_ratio or "4:5"
        elif any(k in low for k in ("square", "1:1")):
            intent.aspect_ratio = intent.aspect_ratio or "1:1"

        explicit_ar = re.search(r"\b(9:16|16:9|1:1|4:5|4:3|21:9)\b", low)
        if explicit_ar:
            intent.aspect_ratio = explicit_ar.group(1)

        # Duration & multi-clip
        intent.target_duration_seconds = _extract_duration_seconds(safe_text)
        intent.multi_clip_count = _extract_multi_clip_count(safe_text)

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

        if any(k in low for k in ("intro shorter", "introduction shorter", "shorter intro", "intro chhota", "intro chota", "trim intro")):
            intent.shorten_intro_seconds = 2.0
            intent.revision_scope = "intro_only"

        # Style & color
        if any(k in low for k in ("cinematic", "cinamtic", "film", "movie", "सिनेमैटिक")):
            intent.creative_style = "premium_cinematic"
            intent.color_preset = "cinematic_warm"
        elif any(k in low for k in ("product", "ad ", "advertisement", "commercial", "promo", "brand")):
            intent.creative_style = "product_commercial"
            intent.color_preset = "vibrant_social"
        elif any(k in low for k in ("corporate", "professional", "business", "recruitment")):
            intent.creative_style = "clean_corporate"
            intent.color_preset = "clean_corporate"
        elif any(k in low for k in ("vintage", "retro")):
            intent.color_preset = "vintage_film"
        elif any(k in low for k in ("black and white", "black & white", "monochrome", "b&w")):
            intent.color_preset = "black_and_white"
        elif any(k in low for k in ("cool", "blue tone")):
            intent.color_preset = "cinematic_cool"

        if any(k in low for k in ("restore previous col", "restore the previous col", "previous color", "previous colour", "purana color")):
            intent.restore_previous_color = True
            intent.revision_scope = "color_restore"

        # Subtitles / Captions
        if any(k in low for k in ("subtitle", "subtitl", "caption", "captions", "सबटाइटल", "कैप्शन")):
            intent.subtitles_requested = True
            if "karaoke" in low or "word" in low:
                intent.subtitle_style = "karaoke_highlight"
            else:
                intent.subtitle_style = "clean_modern"
            if "hindi" in low or DEVANAGARI_RE.search(safe_text):
                intent.subtitle_language = "hi"
            elif "hinglish" in low:
                intent.subtitle_language = "hinglish"
            else:
                intent.subtitle_language = "auto"

        # Music & Volume
        if any(k in low for k in ("music", "bgm", "background song", "गाना", "म्यूजिक")):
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
        if any(k in low for k in ("background noise", "remove noise", "noise hata", "denoise audio")):
            intent.noise_reduction = True
        if any(k in low for k in ("remove echo", "echo")):
            intent.echo_reduction = True

        # Video enhancements & editing ops
        if any(k in low for k in ("remove silence", "silence hata", "cut pauses", "long pauses")):
            intent.remove_silence = True
        if any(k in low for k in ("stabilize", "stabilise", "shaky", "shake")):
            intent.stabilize = True
        if any(k in low for k in ("background blur", "blur background", "portrait blur")):
            intent.background_blur = True
        if "reverse" in low:
            intent.reverse_playback = True
        if any(k in low for k in ("slow motion", "slow-mo", "slomo")):
            intent.speed_multiplier = 0.5
        elif any(k in low for k in ("fast motion", "timelapse", "speed up")):
            intent.speed_multiplier = 1.5
        if any(k in low for k in ("reference", "similar style", "same pacing")):
            intent.use_reference_style = True
        if any(k in low for k in ("brand", "logo", "brand colors", "brand colours")):
            intent.use_brand_kit = True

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
        choice = re.search(r"audio choice:\s*(original|deeper|higher|mute|song)\s*(?:\(short clip highlight #\d+\))?\s*$", low)
        words = re.sub(r"\s+", " ", low.replace("’", "'").replace("vocie", "voice").replace("chanage", "change"))
        if choice:
            intent.audio_choice = choice[1]
        elif re.search(r"(?:do not|don't|dont|never) (?:change|alter|replace|mute|remove|lower|raise).{0,26}(?:voice|audio|sound|song|music)|(?:keep|preserve|restore|retain).{0,20}(?:voice|original audio|original sound)|voice same|voice mat bad|voice change mat|awaz change mat|awaz mat bad|आवाज़ मत बदल", words) or intent.restore_original_voice:
            intent.audio_choice = "original"
        elif re.search(r"\breplace\b(?! (?:the )?(?:background )?(?:song|music|track)).{0,65}\b(song|music|track|audio file|mp3)\b|(?:voice|audio|sound).{0,35}(?:instead|ki jagah|replace).{0,20}(?:song|music|gana|gaana)|(?:song|music) instead of .{0,15}(?:voice|audio)|(?:remove|mute).{0,25}(?:voice|audio).{0,30}(?:song|music)|(?:आवाज|आवाज़).{0,18}गाना", words):
            intent.audio_choice = "song"
        elif re.search(r"\b(?:mute|silence|remove) (?:the |my |original |video )*(?:voice|audio|sound|video)\b|^mute$|(?:voice|awaz|awaaz|audio) (?:hata|mute|band)|आवा[जज़]+़? हट", words):
            intent.audio_choice = "mute"
        elif re.search(r"(?:higher|raise|higher pitched|high pitch|lighter).{0,20}voice|voice.{0,16}(?:higher|high pitch)|(?:awaaz|awaz) patli|आवाज़ पतली", words) or intent.pitch_semitones > 0:
            intent.audio_choice = "higher"
        elif re.search(r"\b(?:change|lower|deepen|deep|deeper|modify|alter) (?:the |my |this |video.s |original |real |video |of |pitch )*voice\b|(?:voice|awaz|awaaz|aawaz) (?:ko |ka |thodi |thoda |sound |more |mujhe )*(?:badal|badl|change|deep|lower|bhari)|आवा[जज़]+़?.{0,12}बदल", words) or intent.pitch_semitones < 0:
            intent.audio_choice = "deeper"
        if intent.audio_choice:
            intent.restore_original_voice = intent.audio_choice == "original"
            intent.voice_modification_requested = not intent.restore_original_voice
            intent.preserve_original_voice = intent.restore_original_voice
            intent.pitch_semitones = {"higher": 3.0, "deeper": -3.0}.get(intent.audio_choice, 0.0)
        # Song names are matched against this project's uploads. Never fetch a
        # command-supplied URL or use the text as a filesystem path.
        music_words = re.sub(r"audio choice:.*$", "", words).strip()
        named = re.search(r'["“]([^"”]{1,180})["”]', music_words)
        file_name = re.search(r'(?<![\w.])([\w.-]+\.(?:mp3|wav|m4a|flac|ogg|aac))\b', music_words)
        cloud = re.search(r"\b(?:latest|last|cloud|generated|library) (?:cloud |generated )?(?:track|music|song|instrumental)\b", music_words)
        mentions_music = re.search(r"\b(?:song|music|bgm|track|instrumental|gaana|gana)\b|गाना|म्यूजिक|संगीत", music_words)
        if mentions_music or file_name or re.search(r"youtube\.com|youtu\.be|spotify\.com", music_words):
            if re.search(r"\b(?:mute|remove|stop|delete|no|without|(?:do not|don't|dont|never) (?:add|play|use)) (?:the |a |any |background |added )*(?:song|music|bgm|track)\b|(?:music|song|gana) hata|गाना हट|(?:music|song|gana) mat lagao", music_words):
                intent.music_action = "remove"
                intent.music_volume_delta = "mute"
                intent.music_requested = False
            elif not re.search(r"\b(?:do not|don't|dont|never) (?:add|use|replace|change|play)\b|mat lagao", music_words):
                if re.search(r"https?://|youtube\.com|youtu\.be|spotify\.com", music_words):
                    raise ValueError("Attach a song you have permission to use. Streaming links are not audio files.")
                if named and re.search(r'(?:song|music|track|bgm|use|add|play|with)\s*(?:named |called )?["“]', music_words):
                    intent.track_name = named[1]
                elif file_name:
                    intent.track_name = file_name[1]
                intent.use_cloud_track = bool(cloud and not intent.track_name)
                intent.fresh_instrumental = bool(re.search(r"\b(?:generate|compose|create|new instrumental)\b", music_words) and not intent.track_name and not cloud)
                for mood in ("ambient", "emotional", "energetic", "relaxing", "corporate", "cinematic"):
                    if re.search(rf"\b{mood}\b", music_words):
                        intent.music_mood = mood
                        break
                if not choice and intent.audio_choice != "original" and re.search(r"\breplace\b.{0,25}(?:voice|audio|sound)\b.{0,15}\bwith\b|\binstead of (?:the |my )?(?:voice|audio|sound)", music_words) and not re.search(r"replace (?:the )?(?:background )?(?:song|music|track)", music_words):
                    intent.audio_choice = "song"
                    intent.voice_modification_requested = True
                    intent.preserve_original_voice = False
                    intent.restore_original_voice = False
                if intent.audio_choice == "song" or intent.track_name or cloud or intent.fresh_instrumental or re.search(
                    r"\b(?:add|play|use|put|mix|include|insert|generate|compose|lagao|laga do|daalo|dalo)\b|गाना लग|संगीत डाल", music_words
                ):
                    intent.music_action = "add"
                    intent.music_requested = True
                elif intent.music_volume_delta in {"softer", "louder"} and has_existing_plan:
                    intent.revision_scope = "music_only"
        return intent
