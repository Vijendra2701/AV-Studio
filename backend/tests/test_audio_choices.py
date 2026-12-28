"""Measure decoded output, not just the plan flags."""
import asyncio
import subprocess

import numpy as np

from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_ai.agents.creative_director import direct_creative_plan
from av_ai.agents.editing_planner import build_editing_plan
from av_audio.enhancement.audio_enhancer import build_voice_audio_filter_chain
from av_backend.schemas.editing_plan import EditingPlanSchema
from av_video.rendering.renderer import execute_editing_plan


def plan_for(text, prior=None, song=False, extra=()):
    intent = asyncio.run(CommandUnderstandingAgent().parse(text, has_existing_plan=prior is not None))
    media = [dict(id="clip", media_type="video", duration_seconds=3.0, analysis_json={})]
    if song:
        media.append(dict(id="track", media_type="audio", duration_seconds=1.0))
    media.extend(extra)
    direction = direct_creative_plan(intent, [])
    plan, _ = build_editing_plan("project", intent, direction, media, prior_plan=prior)
    return EditingPlanSchema.model_validate_json(plan.model_dump_json())


def test_voice_commands():
    for command in ("change the voice of the video", "chanage the vocie", "voice badal do", "आवाज़ बदल दो"):
        assert plan_for(command).voice_policy.pitch_semitones < 0, command
    for command in ("do not change the voice", "keep my voice the same", "make a reel"):
        assert plan_for(command).preserve_original_voice
    try:
        plan_for("replace with song")
    except ValueError as exc:
        assert "Attach a song" in str(exc)
    else:
        raise AssertionError("Missing song must not silently succeed")


def test_rendered_audio_choices(tmp_path):
    def ff(*args):
        return subprocess.check_output(["ffmpeg", "-loglevel", "error", "-y", *args])
    video, song = tmp_path / "in.mp4", tmp_path / "track.wav"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=3", "-f", "lavfi", "-i",
       "sine=f=440:r=44100:d=3", "-c:v", "libx264", "-c:a", "aac", video)
    ff("-f", "lavfi", "-i", "sine=f=880:d=1", song)
    sources = {"clip": (video, "video", {}), "track": (song, "audio", {})}
    prior = None
    for index, (message, hz) in enumerate([
        ("change the voice", 370), ("higher pitch", 523), ("replace voice with song", 880),
        ("restore original voice", 440), ("mute original audio", 0), ("Audio choice: original", 440),
    ]):
        prior = plan_for(message, prior, index >= 2)
        prior.resolution.width, prior.resolution.height = 320, 240
        out = tmp_path / f"{index}.mp4"
        execute_editing_plan(prior, sources, tmp_path / str(index), out,
                             music_file_path=song, audio_filter_chain=build_voice_audio_filter_chain(prior.voice_policy))
        decoded = ff("-i", out, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-")
        samples = np.frombuffer(decoded, dtype="<f4")
        assert abs(len(samples) / 16000 - 3) < 0.14
        data = samples[8000:40000]
        spectrum = abs(np.fft.rfft(data))
        peak = int(np.argmax(spectrum)) / 2
        assert abs(peak - hz) < 4, (message, peak)
        if hz == 880:
            assert spectrum[880] < spectrum[1760] * 0.01
        if hz == 0:
            assert abs(data).max() < 0.001


def test_online_music_commands():
    from av_backend.schemas.editing_plan import BackgroundMusicOperation
    media = [dict(id="beach", media_type="audio", original_filename="Beach.wav", duration_seconds=1),
             dict(id="other", media_type="audio", original_filename="Other.wav", duration_seconds=1),
             dict(id="latest", media_type="cloud_music", analysis_json={})]

    def music(plan):
        return [op for op in plan.operations if isinstance(op, BackgroundMusicOperation)]

    plan = plan_for('Use "Beach.wav" as background music', extra=media)
    assert music(plan)[0].source_id == "beach" and plan.preserve_original_voice
    plan = plan_for("Replace the original audio with my latest cloud track", extra=media)
    assert music(plan)[0].source_id == "latest" and music(plan)[0].source == "generated_music"
    assert plan.voice_policy.source_audio == "replace"
    assert not music(plan_for("Remove the song", prior=plan))
    assert not music(plan_for("Don't add music"))
    assert music(plan_for("Generate energetic music", extra=media))[0].source_id is None
    assert music(plan_for("Add a song and keep my voice", extra=media))[0].source_id == "other"
    for cmd in ('Use "Missing.mp3" as background music', "Use my latest cloud track", "Add song https://example.org/a.mp3"):
        try:
            plan_for(cmd)
        except ValueError:
            continue
        raise AssertionError(cmd)
