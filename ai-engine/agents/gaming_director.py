"""Autonomous AI Gaming Director: game classification, event detection, 10 gaming styles & event-synced edits."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from av_backend.schemas.editing_plan import (
    CameraMotionOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    SoundEffectOperation,
)


@dataclass(frozen=True)
class GamingStyleProfile:
    style_id: str
    display_name: str
    color_preset: str
    transition_style: str
    transition_duration: float
    music_mood: str
    subtitle_style: str
    allow_memes: bool = False
    allow_impact_fx: bool = True
    allow_cinematic_slow_hint: bool = False
    horror_tension_mode: bool = False
    hud_callout_enabled: bool = True
    intro_tagline: str = "GAMEPLAY"
    outro_title: str = "GG • THANKS FOR WATCHING"


GAMING_STYLE_PROFILES: dict[str, GamingStyleProfile] = {
    "professional_gameplay": GamingStyleProfile(
        "professional_gameplay", "Professional Gameplay", "vibrant_social", "whip_pan", 0.22,
        "gaming", "gaming_neon", allow_memes=False, allow_impact_fx=True, hud_callout_enabled=True,
        intro_tagline="PRO GAMEPLAY", outro_title="GG • THANKS FOR WATCHING",
    ),
    "funny_gaming": GamingStyleProfile(
        "funny_gaming", "Funny Gaming", "vibrant_social", "glitch", 0.18,
        "comedy", "gaming_neon", allow_memes=True, allow_impact_fx=True, hud_callout_enabled=True,
        intro_tagline="FUNNY MOMENTS", outro_title="MORE FAILS SOON • SUBSCRIBE",
    ),
    "cinematic_gaming": GamingStyleProfile(
        "cinematic_gaming", "Cinematic Gaming", "cinematic_warm", "cross_dissolve", 0.45,
        "cinematic", "minimal_cinema", allow_memes=False, allow_impact_fx=True, allow_cinematic_slow_hint=True,
        hud_callout_enabled=False, intro_tagline="CINEMATIC CUT", outro_title="THANKS FOR WATCHING",
    ),
    "competitive_gaming": GamingStyleProfile(
        "competitive_gaming", "Competitive Gaming", "teal_orange", "whip_pan", 0.16,
        "action", "gaming_neon", allow_memes=False, allow_impact_fx=True, hud_callout_enabled=True,
        intro_tagline="RANKED MATCH", outro_title="GG WP • SUBSCRIBE",
    ),
    "gaming_highlights": GamingStyleProfile(
        "gaming_highlights", "Gaming Highlights", "vibrant_social", "flash", 0.18,
        "action", "gaming_neon", allow_memes=False, allow_impact_fx=True, allow_cinematic_slow_hint=True,
        hud_callout_enabled=True, intro_tagline="BEST HIGHLIGHTS", outro_title="DROP A LIKE • SUBSCRIBE",
    ),
    "horror_gaming": GamingStyleProfile(
        "horror_gaming", "Horror Gaming", "dark_cinematic", "dip_to_black", 0.45,
        "horror", "minimal_cinema", allow_memes=False, allow_impact_fx=True, horror_tension_mode=True,
        hud_callout_enabled=False, intro_tagline="PLAY AT YOUR OWN RISK", outro_title="SURVIVED • SUBSCRIBE",
    ),
    "gaming_walkthrough": GamingStyleProfile(
        "gaming_walkthrough", "Gaming Walkthrough", "natural", "cross_dissolve", 0.30,
        "ambient", "clean_modern", allow_memes=False, allow_impact_fx=False, hud_callout_enabled=True,
        intro_tagline="FULL WALKTHROUGH", outro_title="NEXT EPISODE UP NEXT",
    ),
    "gaming_montage": GamingStyleProfile(
        "gaming_montage", "Gaming Montage", "moody_contrast", "whip_pan", 0.16,
        "action", "gaming_neon", allow_memes=False, allow_impact_fx=True, allow_cinematic_slow_hint=True,
        hud_callout_enabled=True, intro_tagline="FRAG MONTAGE", outro_title="SUBSCRIBE FOR MORE",
    ),
    "story_based_gaming": GamingStyleProfile(
        "story_based_gaming", "Story-Based Gaming", "film_look", "fade", 0.50,
        "emotional", "minimal_cinema", allow_memes=False, allow_impact_fx=False, hud_callout_enabled=False,
        intro_tagline="STORY MODE", outro_title="TO BE CONTINUED",
    ),
    "gaming_commentary": GamingStyleProfile(
        "gaming_commentary", "Gaming Commentary", "bright_youtube", "smooth_zoom", 0.28,
        "gaming", "gaming_neon", allow_memes=True, allow_impact_fx=True, hud_callout_enabled=True,
        intro_tagline="LIVE COMMENTARY", outro_title="COMMENT YOUR THOUGHTS",
    ),
}

GAME_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("BGMI", "Battle Royale", ("bgmi", "pubg", "battlegrounds mobile", "erangel", "miramar", "livik", "chicken dinner", "pocinki", "pochinki", "m416", "awm")),
    ("Free Fire", "Battle Royale", ("free fire", "freefire", "ff ", "booyah", "bermuda", "alok", "gloo wall", "one tap")),
    ("Valorant", "Tactical FPS", ("valorant", "vandal", "phantom", "jett", "reyna", "sage", "spike", "ace", "radiant", "clutch", "valorant clips")),
    ("GTA", "Open World Action", ("gta", "gta v", "gta 5", "gta6", "grand theft auto", "los santos", "trevor", "franklin", "rp ", "roleplay", "heist")),
    ("Minecraft", "Sandbox Survival", ("minecraft", "creeper", "nether", "ender dragon", "diamond", "bedwars", "survival", "redstone", "steve")),
    ("Horror", "Horror Survival", ("horror", "granny", "phasmophobia", "outlast", "resident evil", "bhoot", "jumpscare", "jump scare", "scary", "haunted", "dar lag")),
    ("Racing", "Racing", ("racing", "forza", "need for speed", "nfs", "f1", "asphalt", "drift", "nitro", "race", "lap", "finish line", "car game")),
    ("COD / FPS", "FPS Shooter", ("call of duty", "cod", "warzone", "apex", "cs2", "csgo", "counter strike", "fortnite", "sniper")),
]

EVENT_LEXICONS: dict[str, tuple[str, ...]] = {
    "headshot": ("headshot", "head shot", "one tap", "onetap", "sar pe", "sir pe", "khopdi", "boom headshot", "sniped"),
    "clutch": ("clutch", "1v2", "1v3", "1v4", "1v5", "solo squad", "last man", "impossible win", "bach gaya", "akhiri banda"),
    "kill": ("kill", "knock", "finish", "eliminat", "downed", "squad wipe", "triple kill", "double kill", "mar diya", "gaya", "khatam", "boom", "frag"),
    "victory": ("victory", "winner", "chicken dinner", "booyah", "we won", "won the match", "gg ez", "jeet gaye", "jeete", "champion", "ace"),
    "defeat": ("defeat", "we lost", "dead", "eliminated", "game over", "mar gaya", "haar gaye", "rip", "wasted", "killed me"),
    "funny_moment": ("funny", "haha", "lol", "lmao", "wtf", "are bhai", "arey bhai", "arre bhai", "noob", "oops", "fail", "troll", "maza", "comedy", "haso", "khatam tata"),
    "reaction": ("oh my god", "omg", "no way", "bro what", "kya tha ye", "op bolte", "bawaal", "insane", "crazy", "unreal", "bhai sahab"),
    "mission": ("mission", "quest", "objective", "heist", "level ", "stage ", "checkpoint", "boss fight", "boss", "task complete"),
    "achievement": ("achievement", "trophy", "unlocked", "milestone", "new record", "high score", "ranked up", "promotion", "mvp"),
    "intense_battle": ("fight", "rush", "push", "enemy", "enemies", "zone", "storm", "shoot", "gunfight", "attack", "ambush", "drift", "nitro", "chase"),
}

HINGLISH_GAMING_CAPTIONS: dict[str, list[str]] = {
    "headshot": ["HEADSHOT!", "ONE TAP OP!", "BOOM HEADSHOT!"],
    "clutch": ["CLUTCH GOD!", "INSANE CLUTCH!", "NO WAY!"],
    "kill": ["ELIMINATED!", "CLEAN KILL!", "DOWN!"],
    "victory": ["VICTORY!", "GG EZ!", "WINNER!"],
    "defeat": ["RIP!", "ARE BHAI BHAI!", "KHATAM!"],
    "funny_moment": ["ARE BHAI BHAI!", "NOOB MOMENT!", "WAIT FOR IT..."],
    "reaction": ["OP BOLTE!", "BHAI SAHAB!", "NO WAY!"],
    "horror": ["DON'T LOOK!", "DAR LAG GAYA!", "WATCH OUT!"],
}


@dataclass
class GameplayEvent:
    event_type: str
    start_seconds: float
    end_seconds: float
    confidence: float
    source: str
    label: str


@dataclass
class GamingPlanBundle:
    game_name: str
    game_category: str
    gaming_style: str
    gaming_style_label: str
    events: list[GameplayEvent] = field(default_factory=list)
    chapters: list[dict[str, Any]] = field(default_factory=list)
    graphics: list[MotionGraphicOperation] = field(default_factory=list)
    camera_ops: list[CameraMotionOperation] = field(default_factory=list)
    meme_ops: list[MemeEffectOperation] = field(default_factory=list)
    sfx_ops: list[SoundEffectOperation] = field(default_factory=list)
    end_screen_window_seconds: float = 0.0
    gaming_profile: dict[str, Any] = field(default_factory=dict)


def _combined_text(instruction: str, media_analyses: list[dict[str, Any]], project_title: str = "") -> str:
    tr = " ".join(
        str(seg.get("text") or "")
        for m in media_analyses
        for seg in (m.get("transcript") or [])
    )
    return f"{project_title} {instruction} {tr}".strip()


def detect_is_gaming_context(
    instruction: str,
    editing_style: str | None = None,
    media_analyses: list[dict[str, Any]] | None = None,
    project_title: str = "",
) -> bool:
    if (editing_style or "").lower() == "gaming" or (editing_style or "").lower() in GAMING_STYLE_PROFILES:
        return True
    hay = _combined_text(instruction, media_analyses or [], project_title).lower()
    if any(k in hay for k in ("gaming", "gameplay", "game video", "montage", "walkthrough", "esports", "frag", "kill streak", "headshot", "clutch")):
        return True
    for _, _, tokens in GAME_RULES:
        for tok in tokens:
            if len(tok.strip()) >= 4 and tok in hay:
                return True
    return False


def classify_game_and_category(
    instruction: str,
    media_analyses: list[dict[str, Any]],
    project_title: str = "",
) -> dict[str, Any]:
    hay = _combined_text(instruction, media_analyses, project_title).lower()
    best_game = "Gameplay"
    best_cat = "Gaming"
    best_hits: list[str] = []
    for game, cat, tokens in GAME_RULES:
        hits = [tok.strip() for tok in tokens if re.search(rf"\b{re.escape(tok.strip())}\b", hay)]
        if len(hits) > len(best_hits):
            best_game = game
            best_cat = cat
            best_hits = hits

    conf = min(0.96, 0.55 + 0.15 * len(best_hits)) if best_hits else 0.45
    return {
        "game": best_game,
        "category": best_cat,
        "confidence": round(conf, 2),
        "matched_signals": best_hits[:6],
    }


def resolve_gaming_style(
    explicit_gaming_style: str | None,
    instruction: str,
    game_info: dict[str, Any],
    media_analyses: list[dict[str, Any]],
) -> GamingStyleProfile:
    exp = (explicit_gaming_style or "").strip().lower().replace("-", "_").replace(" ", "_")
    if exp in GAMING_STYLE_PROFILES:
        return GAMING_STYLE_PROFILES[exp]

    low = (instruction or "").lower()
    for phrase_group, sid in (
        (("funny gaming", "comedy gaming", "funny moment", "gaming meme", "meme gaming"), "funny_gaming"),
        (("cinematic gaming", "cinematic gameplay"), "cinematic_gaming"),
        (("competitive gaming", "ranked", "esports", "tournament", "scrim"), "competitive_gaming"),
        (("gaming highlight", "highlights", "best moments", "top plays"), "gaming_highlights"),
        (("horror gaming", "horror game", "scary game", "jumpscare", "bhoot"), "horror_gaming"),
        (("walkthrough", "playthrough", "full mission", "guide"), "gaming_walkthrough"),
        (("montage", "frag movie", "fragmovie", "beat sync edit"), "gaming_montage"),
        (("story based", "story-based", "story mode", "campaign", "cutscene"), "story_based_gaming"),
        (("gaming commentary", "commentary", "reaction"), "gaming_commentary"),
        (("professional gameplay", "pro gameplay"), "professional_gameplay"),
    ):
        if any(p in low for p in phrase_group):
            return GAMING_STYLE_PROFILES[sid]

    if game_info.get("game") == "Horror":
        return GAMING_STYLE_PROFILES["horror_gaming"]
    for m in media_analyses:
        tel = m.get("gaming_telemetry") or {}
        if float(tel.get("dark_ratio") or 0.0) >= 0.55 and not tel.get("red_alert_timestamps"):
            return GAMING_STYLE_PROFILES["horror_gaming"]
    if any(w in low for w in ("funny", "meme", "comedy", "haso", "roast")):
        return GAMING_STYLE_PROFILES["funny_gaming"]
    if any(w in low for w in ("cinematic", "epic", "movie")):
        return GAMING_STYLE_PROFILES["cinematic_gaming"]
    return GAMING_STYLE_PROFILES["professional_gameplay"]


def detect_gameplay_events(
    media_analyses: list[dict[str, Any]],
    total_duration: float,
    instruction: str = "",
) -> list[GameplayEvent]:
    """Detect real gameplay events strictly from transcript (EN/HI/Hinglish), audio diagnostics, and visual telemetry."""
    events: list[GameplayEvent] = []
    if total_duration <= 0.2:
        return events

    for m in media_analyses:
        for seg in m.get("transcript") or []:
            txt = str(seg.get("text") or "").lower()
            st = max(0.0, min(total_duration - 0.1, float(seg.get("start") or 0.0)))
            en = min(total_duration, max(st + 0.6, float(seg.get("end") or st + 1.4)))
            if not txt:
                continue
            for ev_type, words in EVENT_LEXICONS.items():
                if any(w in txt for w in words):
                    events.append(
                        GameplayEvent(
                            event_type=ev_type,
                            start_seconds=round(st, 2),
                            end_seconds=round(en, 2),
                            confidence=0.86,
                            source="transcript",
                            label=ev_type.replace("_", " ").title(),
                        )
                    )
                    break

    for m in media_analyses:
        tel = m.get("gaming_telemetry") or {}
        for t in (tel.get("red_alert_timestamps") or [])[:4]:
            ts = float(t)
            if 0.2 <= ts <= total_duration - 0.2:
                events.append(
                    GameplayEvent(
                        event_type="intense_battle",
                        start_seconds=round(ts, 2),
                        end_seconds=round(min(total_duration, ts + 1.4), 2),
                        confidence=0.68,
                        source="telemetry",
                        label="Combat Alert",
                    )
                )
        for t in (tel.get("flash_timestamps") or [])[:4]:
            ts = float(t)
            if 0.2 <= ts <= total_duration - 0.2:
                events.append(
                    GameplayEvent(
                        event_type="intense_battle",
                        start_seconds=round(ts, 2),
                        end_seconds=round(min(total_duration, ts + 1.1), 2),
                        confidence=0.62,
                        source="telemetry",
                        label="Impact Flash",
                    )
                )
        for t in (tel.get("motion_spikes") or [])[:4]:
            ts = float(t)
            if 0.3 <= ts <= total_duration - 0.3:
                events.append(
                    GameplayEvent(
                        event_type="intense_battle",
                        start_seconds=round(ts, 2),
                        end_seconds=round(min(total_duration, ts + 1.5), 2),
                        confidence=0.60,
                        source="telemetry",
                        label="Action Spike",
                    )
                )

    for m in media_analyses:
        audio = m.get("audio") or {}
        for bt in (audio.get("beat_timestamps") or [])[:3]:
            ts = float(bt)
            if 0.5 <= ts <= total_duration - 0.5 and not any(abs(e.start_seconds - ts) < 1.2 for e in events):
                events.append(
                    GameplayEvent(
                        event_type="intense_battle",
                        start_seconds=round(ts, 2),
                        end_seconds=round(min(total_duration, ts + 1.0), 2),
                        confidence=0.52,
                        source="audio",
                        label="Energy Peak",
                    )
                )

    events.sort(key=lambda e: (e.start_seconds, -e.confidence))
    deduped: list[GameplayEvent] = []
    for ev in events:
        if deduped and abs(ev.start_seconds - deduped[-1].start_seconds) < 1.35:
            if ev.confidence > deduped[-1].confidence:
                deduped[-1] = ev
        else:
            deduped.append(ev)

    return deduped[:12]


def _pick_caption(ev_type: str, style_id: str, idx: int) -> str:
    pool = HINGLISH_GAMING_CAPTIONS["horror"] if style_id == "horror_gaming" else HINGLISH_GAMING_CAPTIONS.get(ev_type, HINGLISH_GAMING_CAPTIONS["reaction"])
    return pool[idx % len(pool)]


def build_gaming_edit_plan_elements(
    *,
    instruction: str,
    gaming_style_hint: str | None,
    media_analyses: list[dict[str, Any]],
    total_duration: float,
    brand_profile: dict[str, Any] | None = None,
    project_title: str = "",
    has_explicit_timed_ops: bool = False,
) -> GamingPlanBundle:
    """Assemble grounded, duration-preserving YouTube Gaming editing elements without lengthening the clip."""
    game_info = classify_game_and_category(instruction, media_analyses, project_title)
    style = resolve_gaming_style(gaming_style_hint, instruction, game_info, media_analyses)
    events = detect_gameplay_events(media_analyses, total_duration, instruction)
    low = (instruction or "").lower()

    accent = (brand_profile or {}).get("accent_color") or (
        "#EF4444" if style.horror_tension_mode else (
            "#22D3EE" if style.style_id in {"competitive_gaming", "gaming_montage"} else "#7C3AED"
        )
    )
    channel_name = (brand_profile or {}).get("name") or ""
    game_label = game_info["game"]

    graphics: list[MotionGraphicOperation] = []
    camera_ops: list[CameraMotionOperation] = []
    meme_ops: list[MemeEffectOperation] = []
    sfx_ops: list[SoundEffectOperation] = []
    chapters: list[dict[str, Any]] = []

    if total_duration >= 11.0:
        chapters.append({"start_seconds": 0.0, "title": f"{game_label} • Opening Hook"})
        for ev in events[:5]:
            if 2.0 < ev.start_seconds < total_duration - 5.0:
                if not chapters or abs(ev.start_seconds - chapters[-1]["start_seconds"]) >= 3.0:
                    chapters.append({"start_seconds": round(ev.start_seconds, 1), "title": ev.label})
        end_win = min(20.0, max(5.0, round(total_duration * 0.14, 1))) if total_duration >= 25.0 else min(4.0, round(total_duration * 0.22, 1))
        outro_st = round(max(2.0, total_duration - end_win), 1)
        if outro_st > chapters[-1]["start_seconds"] + 2.0:
            chapters.append({"start_seconds": outro_st, "title": "Outro & End Screen"})
    else:
        end_win = 0.0

    no_intro = bool(re.search(r"\b(?:no|without|skip)\s+(?:the\s+)?intro\b", low))
    no_outro = bool(re.search(r"\b(?:no|without|skip)\s+(?:the\s+)?(?:outro|end[\s-]?screen)\b", low))
    no_memes = bool(re.search(r"\b(?:no|without|skip)\s+(?:the\s+)?memes?\b", low))
    no_sub = bool(re.search(r"\b(?:no|without|skip)\s+(?:the\s+)?(?:subscribe|cta)\b", low))

    if not no_intro and total_duration >= 4.0 and not has_explicit_timed_ops:
        intro_dur = min(2.4, max(1.4, total_duration * 0.22))
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="gaming_intro",
                title=(channel_name or game_label).upper()[:30],
                subtitle=f"{game_label.upper()} • {style.intro_tagline}",
                start_seconds=0.15,
                end_seconds=round(0.15 + intro_dur, 2),
                position="top_left",
                accent_color=accent,
                animation="slide_left",
            )
        )
        sfx_ops.append(
            SoundEffectOperation(query="whoosh transition", start_seconds=0.15, duration_seconds=0.7, volume=0.28, loop=False)
        )

    kill_count = 0
    for idx, ev in enumerate(events[:5]):
        dur = round(min(1.6, max(0.55, ev.end_seconds - ev.start_seconds)), 2)
        if ev.event_type in {"headshot", "kill", "clutch", "victory"} and style.allow_impact_fx:
            camera_ops.append(
                CameraMotionOperation(
                    effect="fast_punch_in",
                    at_seconds=ev.start_seconds,
                    duration_seconds=min(1.3, dur),
                    intensity=1.22 if ev.event_type in {"headshot", "clutch"} else 1.15,
                )
            )
        if ev.event_type == "headshot":
            kill_count += 1
            meme_ops.append(
                MemeEffectOperation(
                    effect_type="headshot_flash",
                    caption=_pick_caption("headshot", style.style_id, idx),
                    sfx_query="headshot impact",
                    at_seconds=ev.start_seconds,
                    duration_seconds=min(0.9, dur),
                )
            )
            sfx_ops.append(SoundEffectOperation(query="headshot impact", start_seconds=ev.start_seconds, duration_seconds=0.9, volume=0.45, loop=False))
            if style.hud_callout_enabled and ev.source == "transcript":
                graphics.append(
                    MotionGraphicOperation(
                        graphic_kind="kill_counter",
                        title=f"KILL {kill_count}",
                        subtitle="HEADSHOT",
                        start_seconds=ev.start_seconds,
                        end_seconds=round(min(total_duration - 0.1, ev.start_seconds + 2.0), 2),
                        position="top_right",
                        accent_color="#FACC15",
                        animation="pop",
                    )
                )
        elif ev.event_type == "kill":
            kill_count += 1
            if style.hud_callout_enabled and ev.source == "transcript":
                graphics.append(
                    MotionGraphicOperation(
                        graphic_kind="kill_counter",
                        title=f"ELIMINATION #{kill_count}",
                        subtitle=game_label,
                        start_seconds=ev.start_seconds,
                        end_seconds=round(min(total_duration - 0.1, ev.start_seconds + 1.8), 2),
                        position="top_right",
                        accent_color=accent,
                        animation="pop",
                    )
                )
                sfx_ops.append(SoundEffectOperation(query="kill ping", start_seconds=ev.start_seconds, duration_seconds=0.6, volume=0.35, loop=False))
        elif ev.event_type in {"achievement", "victory"} and ev.source == "transcript":
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="achievement_badge",
                    title="VICTORY!" if ev.event_type == "victory" else "ACHIEVEMENT UNLOCKED",
                    subtitle=ev.label,
                    start_seconds=ev.start_seconds,
                    end_seconds=round(min(total_duration - 0.1, ev.start_seconds + 2.4), 2),
                    position="top_center",
                    accent_color="#22C55E",
                    animation="pop",
                )
            )
            sfx_ops.append(SoundEffectOperation(query="victory chime", start_seconds=ev.start_seconds, duration_seconds=1.1, volume=0.40, loop=False))
        elif ev.event_type == "intense_battle" and style.allow_impact_fx and len(camera_ops) < 4:
            camera_ops.append(
                CameraMotionOperation(
                    effect="dynamic_zoom",
                    at_seconds=ev.start_seconds,
                    duration_seconds=min(1.4, dur),
                    intensity=1.12,
                )
            )
            if style.style_id in {"competitive_gaming", "gaming_montage"} and len(meme_ops) < 2:
                meme_ops.append(
                    MemeEffectOperation(
                        effect_type="glitch_pulse",
                        caption="",
                        sfx_query="glitch burst",
                        at_seconds=ev.start_seconds,
                        duration_seconds=0.45,
                    )
                )
                sfx_ops.append(SoundEffectOperation(query="glitch burst", start_seconds=ev.start_seconds, duration_seconds=0.45, volume=0.28, loop=False))
        elif ev.event_type == "funny_moment" and style.allow_memes and not no_memes:
            meme_ops.append(
                MemeEffectOperation(
                    effect_type="reaction_sticker",
                    caption=_pick_caption("funny_moment", style.style_id, idx),
                    sfx_query="cartoon boing pop",
                    at_seconds=ev.start_seconds,
                    duration_seconds=min(1.3, dur),
                )
            )
            sfx_ops.append(SoundEffectOperation(query="cartoon boing pop", start_seconds=ev.start_seconds, duration_seconds=0.8, volume=0.38, loop=False))
        elif ev.event_type == "defeat" and style.allow_memes and not no_memes:
            meme_ops.append(
                MemeEffectOperation(
                    effect_type="dramatic_bw",
                    caption=_pick_caption("defeat", style.style_id, idx),
                    sfx_query="record scratch",
                    at_seconds=ev.start_seconds,
                    duration_seconds=min(1.2, dur),
                )
            )
            sfx_ops.append(SoundEffectOperation(query="record scratch", start_seconds=ev.start_seconds, duration_seconds=0.9, volume=0.36, loop=False))

    if style.horror_tension_mode and not events and total_duration >= 6.0:
        st_h = round(total_duration * 0.48, 2)
        sfx_ops.append(SoundEffectOperation(query="jumpscare horror sting", start_seconds=st_h, duration_seconds=1.1, volume=0.34, loop=False))

    if not meme_ops and not no_memes and (style.style_id == "funny_gaming" or "funny" in low or "meme" in low):
        t_m = round(min(max(0.8, total_duration * 0.42), max(0.9, total_duration - 1.2)), 2)
        meme_ops.append(
            MemeEffectOperation(
                effect_type="reaction_sticker",
                caption="ARE BHAI BHAI!" if any(w in low for w in ("hindi", "hinglish", "bhai", "indian")) else "WAIT FOR IT...",
                sfx_query="cartoon boing pop",
                at_seconds=t_m,
                duration_seconds=min(1.2, max(0.5, total_duration - t_m - 0.1)),
            )
        )
        sfx_ops.append(SoundEffectOperation(query="cartoon boing pop", start_seconds=t_m, duration_seconds=0.75, volume=0.36, loop=False))

    if not no_sub and not has_explicit_timed_ops and total_duration >= 8.0:
        cta_st = round(min(total_duration * 0.62, max(2.5, total_duration - end_win - 3.6)), 2)
        if cta_st + 2.4 <= total_duration - 0.2:
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="bell_cta",
                    title="Subscribe",
                    items=["subscribe", "bell"],
                    start_seconds=cta_st,
                    end_seconds=round(cta_st + min(2.8, total_duration - cta_st - 0.1), 2),
                    position="bottom_right",
                    accent_color=accent,
                    animation="pop",
                )
            )
            sfx_ops.append(SoundEffectOperation(query="bell notification", start_seconds=round(cta_st + 1.1, 2), duration_seconds=0.7, volume=0.25, loop=False))

    if total_duration >= 22.0 and not has_explicit_timed_ops:
        like_st = round(total_duration * 0.30, 2)
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="like_comment_share",
                title="Drop a Like!",
                items=["like", "comment", "share"],
                start_seconds=like_st,
                end_seconds=round(min(total_duration - 1.0, like_st + 2.4), 2),
                position="bottom_right",
                accent_color=accent,
                animation="pop",
            )
        )

    if total_duration >= 35.0 and not has_explicit_timed_ops:
        q_st = round(total_duration * 0.50, 2)
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="engagement_question",
                title="Best moment so far?",
                subtitle="Comment timestamp below!",
                start_seconds=q_st,
                end_seconds=round(min(total_duration - end_win - 1.0, q_st + 2.8), 2),
                position="top_left",
                accent_color=accent,
                animation="slide_left",
            )
        )

    if not no_outro and total_duration >= 12.0 and not has_explicit_timed_ops:
        outro_span = end_win if end_win >= 2.5 else min(4.0, total_duration * 0.22)
        outro_st = round(max(1.0, total_duration - outro_span), 2)
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="gaming_outro",
                title=style.outro_title,
                subtitle=f"{channel_name or game_label} • End Screen Area",
                start_seconds=outro_st,
                end_seconds=round(total_duration - 0.08, 2),
                position="full",
                accent_color=accent,
                animation="fade",
            )
        )

    hud_zone = "bottom_center"
    for m in media_analyses:
        hz = (m.get("gaming_telemetry") or {}).get("hud_safe_zone")
        if hz:
            hud_zone = hz
            break

    profile = {
        "game": game_info["game"],
        "category": game_info["category"],
        "confidence": game_info["confidence"],
        "gaming_style": style.style_id,
        "gaming_style_label": style.display_name,
        "detected_events_count": len(events),
        "events": [asdict(e) for e in events],
        "kill_events_detected": kill_count,
        "end_screen_window_seconds": end_win,
        "hud_safe_zone": hud_zone,
        "preserve_original_fps": True,
        "auto_stabilize_skipped": True,
    }

    return GamingPlanBundle(
        game_name=game_info["game"],
        game_category=game_info["category"],
        gaming_style=style.style_id,
        gaming_style_label=style.display_name,
        events=events,
        chapters=chapters,
        graphics=graphics[:8],
        camera_ops=camera_ops[:6],
        meme_ops=meme_ops[:4],
        sfx_ops=sfx_ops[:5],
        end_screen_window_seconds=end_win,
        gaming_profile=profile,
    )
