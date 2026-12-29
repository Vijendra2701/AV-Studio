"""Complete 30-Style Autonomous AI Editing Catalog & Auto Style Classifier (Section 20)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EditingStyleProfile:
    style_id: str
    display_name: str
    aspect_ratio: str
    color_preset: str
    transition_style: str
    transition_duration: float
    music_mood: str
    subtitle_style: str
    target_shot_duration: float
    enable_retention_zooms: bool = False
    enable_youtube_structure: bool = False
    enable_progress_bar: bool = False
    filler_removal_default: bool = False
    default_subtitles: bool = False


EDITING_STYLE_CATALOG: dict[str, EditingStyleProfile] = {
    "professional_youtube": EditingStyleProfile("professional_youtube", "Professional YouTube", "16:9", "bright_youtube", "cross_dissolve", 0.4, "corporate", "clean_modern", 4.0, True, True, False, True, False),
    "cinematic": EditingStyleProfile("cinematic", "Cinematic", "16:9", "cinematic_warm", "fade", 0.65, "cinematic", "minimal_cinema", 5.5, False, False, False, False, False),
    "educational": EditingStyleProfile("educational", "Educational", "16:9", "natural", "slide_left", 0.35, "corporate", "clean_modern", 4.5, True, True, True, True, True),
    "documentary": EditingStyleProfile("documentary", "Documentary", "16:9", "documentary", "cross_dissolve", 0.6, "documentary", "documentary", 5.2, False, True, False, True, True),
    "talking_head": EditingStyleProfile("talking_head", "Talking Head", "16:9", "bright_youtube", "jump_cut", 0.15, "ambient", "clean_modern", 3.5, True, True, False, True, False),
    "podcast": EditingStyleProfile("podcast", "Podcast", "16:9", "natural", "j_cut", 0.35, "ambient", "clean_modern", 6.0, True, True, False, True, False),
    "interview": EditingStyleProfile("interview", "Interview", "16:9", "natural", "l_cut", 0.35, "ambient", "documentary", 5.5, True, True, False, True, False),
    "funny_meme": EditingStyleProfile("funny_meme", "Funny and Meme", "9:16", "vibrant_social", "glitch", 0.2, "comedy", "youtube_shorts", 2.0, True, False, True, True, True),
    "gaming": EditingStyleProfile("gaming", "Gaming", "16:9", "vibrant_social", "whip_pan", 0.22, "energetic", "word_pop", 2.2, True, True, False, False, True),
    "travel_vlog": EditingStyleProfile("travel_vlog", "Travel Vlog", "16:9", "travel", "light_leak", 0.45, "travel", "minimal_cinema", 3.2, True, True, False, False, False),
    "daily_vlog": EditingStyleProfile("daily_vlog", "Daily Vlog", "16:9", "warm", "cross_dissolve", 0.35, "vlog", "clean_modern", 3.0, True, True, False, True, False),
    "tech_review": EditingStyleProfile("tech_review", "Technology Review", "16:9", "teal_orange", "slide_left", 0.30, "corporate", "clean_modern", 3.6, True, True, True, True, False),
    "product_review": EditingStyleProfile("product_review", "Product Review", "16:9", "product_ad", "smooth_zoom", 0.35, "corporate", "clean_modern", 3.5, True, True, False, True, False),
    "product_ad": EditingStyleProfile("product_ad", "Product Advertisement", "9:16", "product_ad", "flash", 0.25, "energetic", "word_pop", 1.8, True, False, False, False, True),
    "luxury_ad": EditingStyleProfile("luxury_ad", "Luxury Advertisement", "16:9", "luxury", "dip_to_black", 0.6, "luxury", "minimal_cinema", 4.5, False, False, False, False, False),
    "corporate": EditingStyleProfile("corporate", "Corporate", "16:9", "professional_corporate", "cross_dissolve", 0.45, "corporate", "clean_modern", 4.5, False, False, False, True, False),
    "wedding": EditingStyleProfile("wedding", "Wedding", "16:9", "wedding", "light_leak", 0.75, "romantic", "minimal_cinema", 5.0, False, False, False, False, False),
    "motivational": EditingStyleProfile("motivational", "Motivational", "9:16", "moody_contrast", "dip_to_black", 0.4, "motivational", "karaoke_highlight", 2.6, True, False, True, False, True),
    "storytelling": EditingStyleProfile("storytelling", "Storytelling", "16:9", "film_look", "film_burn", 0.55, "emotional", "minimal_cinema", 4.5, True, True, False, False, False),
    "news": EditingStyleProfile("news", "News", "16:9", "professional_corporate", "wipe", 0.25, "corporate", "documentary", 3.8, False, False, False, True, True),
    "tutorial": EditingStyleProfile("tutorial", "Tutorial", "16:9", "natural", "slide_right", 0.3, "corporate", "clean_modern", 4.2, True, True, True, True, False),
    "fitness": EditingStyleProfile("fitness", "Fitness", "9:16", "vibrant_social", "whip_pan", 0.2, "energetic", "youtube_shorts", 1.8, True, False, True, False, True),
    "food_cooking": EditingStyleProfile("food_cooking", "Food and Cooking", "9:16", "warm", "cross_dissolve", 0.35, "happy", "clean_modern", 2.5, True, False, False, False, False),
    "fashion": EditingStyleProfile("fashion", "Fashion", "9:16", "luxury", "flash", 0.25, "luxury", "minimal_cinema", 2.0, True, False, False, False, False),
    "real_estate": EditingStyleProfile("real_estate", "Real Estate", "16:9", "bright_youtube", "smooth_zoom", 0.5, "ambient", "clean_modern", 4.0, False, True, False, False, False),
    "business_finance": EditingStyleProfile("business_finance", "Business and Finance", "16:9", "professional_corporate", "slide_left", 0.35, "corporate", "clean_modern", 3.8, True, True, True, True, False),
    "youtube_shorts": EditingStyleProfile("youtube_shorts", "YouTube Shorts", "9:16", "vibrant_social", "whip_pan", 0.2, "energetic", "youtube_shorts", 2.0, True, False, True, True, True),
    "instagram_reels": EditingStyleProfile("instagram_reels", "Instagram Reels", "9:16", "cinematic_warm", "cross_dissolve", 0.3, "cinematic", "karaoke_highlight", 2.4, True, False, False, False, True),
    "minimal_professional": EditingStyleProfile("minimal_professional", "Minimal Professional", "16:9", "natural", "fade", 0.4, "ambient", "minimal_cinema", 5.0, False, False, False, True, False),
    "auto_ai_director": EditingStyleProfile("auto_ai_director", "Fully Automatic AI Director", "9:16", "cinematic_warm", "cross_dissolve", 0.4, "cinematic", "clean_modern", 3.0, True, False, False, False, False),
}


def resolve_editing_style(
    explicit_style: str | None,
    platform: str | None,
    instruction: str,
    media_analyses: list[dict[str, Any]],
) -> EditingStyleProfile:
    """Resolve user-selected style OR intelligently pick one when 'auto_ai_director'."""
    key = (explicit_style or "").strip().lower().replace(" ", "_").replace("&", "").replace("__", "_")
    if key in EDITING_STYLE_CATALOG and key != "auto_ai_director":
        return EDITING_STYLE_CATALOG[key]

    low = (instruction or "").lower()
    if any(k in low for k in ("luxury", "premium brand", "high end", "gold watch")):
        return EDITING_STYLE_CATALOG["luxury_ad"]
    if any(k in low for k in ("podcast", "interview")):
        return EDITING_STYLE_CATALOG["interview" if "interview" in low else "podcast"]
    if any(k in low for k in ("tutorial", "screen recording", "how to", "step by step")):
        return EDITING_STYLE_CATALOG["tutorial"]
    if any(k in low for k in ("educational", "education", "lesson", "lecture", "explain")):
        return EDITING_STYLE_CATALOG["educational"]
    if any(k in low for k in ("meme", "funny", "comedy", "roast")):
        return EDITING_STYLE_CATALOG["funny_meme"]
    if "documentary" in low:
        return EDITING_STYLE_CATALOG["documentary"]
    if any(k in low for k in ("tech review", "gadget", "unboxing")):
        return EDITING_STYLE_CATALOG["tech_review"]
    if "product review" in low:
        return EDITING_STYLE_CATALOG["product_review"]
    if "product" in low and any(k in low for k in ("ad", "commercial", "promo")):
        return EDITING_STYLE_CATALOG["product_ad"]
    if any(k in low for k in ("talking head", "face cam")):
        return EDITING_STYLE_CATALOG["talking_head"]
    if "gaming" in low or "gameplay" in low:
        return EDITING_STYLE_CATALOG["gaming"]
    if any(k in low for k in ("finance", "stock", "invest", "business")):
        return EDITING_STYLE_CATALOG["business_finance"]
    if any(k in low for k in ("travel", "trip", "vlog")):
        return EDITING_STYLE_CATALOG["travel_vlog" if "travel" in low else "daily_vlog"]
    if "wedding" in low:
        return EDITING_STYLE_CATALOG["wedding"]
    if "cooking" in low or "recipe" in low or "food" in low:
        return EDITING_STYLE_CATALOG["food_cooking"]
    if "fashion" in low or "outfit" in low:
        return EDITING_STYLE_CATALOG["fashion"]
    if "fitness" in low or "workout" in low or "gym" in low:
        return EDITING_STYLE_CATALOG["fitness"]
    if "real estate" in low or "property" in low:
        return EDITING_STYLE_CATALOG["real_estate"]
    if "motivational" in low or "inspire" in low:
        return EDITING_STYLE_CATALOG["motivational"]
    if "storytelling" in low or "story time" in low:
        return EDITING_STYLE_CATALOG["storytelling"]
    if "news" in low or "breaking" in low:
        return EDITING_STYLE_CATALOG["news"]
    if "corporate" in low or "company" in low:
        return EDITING_STYLE_CATALOG["corporate"]
    if "youtube short" in low or platform == "youtube_shorts":
        return EDITING_STYLE_CATALOG["youtube_shorts"]
    if "youtube" in low or platform == "youtube_video":
        return EDITING_STYLE_CATALOG["professional_youtube"]
    if "minimal" in low:
        return EDITING_STYLE_CATALOG["minimal_professional"]
    if "cinematic" in low:
        return EDITING_STYLE_CATALOG["cinematic"]

    total_dur = max((float(m.get("duration_seconds") or 0.0) for m in media_analyses), default=0.0)
    if platform == "youtube_video" or total_dur > 45.0:
        return EDITING_STYLE_CATALOG["professional_youtube"]
    return EDITING_STYLE_CATALOG["instagram_reels"]
