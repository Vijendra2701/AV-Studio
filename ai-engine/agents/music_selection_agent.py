"""Music Selection Agent mapping tone, category, speech density, and query semantics."""

from __future__ import annotations

from dataclasses import dataclass

from av_ai.agents.command_understanding import ParsedCommandIntent


@dataclass
class MusicSelectionDecision:
    mood: str
    search_query: str | None
    specific_song_name: str | None
    volume: float
    duck_under_speech: bool


def decide_music_selection(
    intent: ParsedCommandIntent,
    media_analyses: list[dict],
    default_mood: str = "cinematic",
) -> MusicSelectionDecision:
    mood = intent.music_mood or default_mood
    speech_present = any((m.get("audio") or {}).get("speech_detected") for m in media_analyses)
    # Duck strongly during dialogue so original voice stays crisp
    base_vol = 0.14 if speech_present else 0.24
    if intent.music_volume_delta == "softer":
        base_vol = 0.08
    elif intent.music_volume_delta == "louder":
        base_vol = 0.34
    if intent.audio_choice == "song":
        base_vol = 0.95

    return MusicSelectionDecision(
        mood=mood,
        search_query=intent.music_search_query,
        specific_song_name=intent.specific_song_name,
        volume=base_vol,
        duck_under_speech=intent.audio_choice != "song",
    )
