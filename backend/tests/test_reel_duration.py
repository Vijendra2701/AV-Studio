import subprocess
import pytest
from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_ai.agents.creative_director import direct_creative_plan
from av_ai.agents.editing_planner import build_editing_plan
from av_ai.validation.plan_validator import validate_editing_plan
from av_backend.schemas.editing_plan import TransitionOperation, TrimOperation
from av_video.analysis.inspector import probe_media
from av_video.quality_checks.qa_inspector import inspect_rendered_video
from av_video.rendering.renderer import execute_editing_plan


async def reel(duration):
    intent = await CommandUnderstandingAgent().parse("Create a 15-second Instagram reel")
    scenes = [{"start_seconds": i, "end_seconds": i+1} for i in range(int(duration))]
    source = dict(id="src", duration_seconds=duration, media_type="video",
                  width=180, height=320, analysis_json={"scenes": scenes})
    plan, _ = build_editing_plan("project", intent, direct_creative_plan(
        intent=intent, media_analyses=[source["analysis_json"]]), [source])
    plan.resolution.width, plan.resolution.height = 180, 320
    plan.quality_checks = ["duration"]
    return plan


@pytest.mark.asyncio
@pytest.mark.parametrize("duration,audio", [(10.39,15), (15,10.39), (19,19)])
async def test_reel_picture_length(tmp_path,duration,audio):
    src, out = tmp_path/"source.mp4", tmp_path/"final.mp4"
    subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i",
                    f"testsrc2=s=180x320:r=25:d={duration}","-f","lavfi","-i",
                    f"anullsrc=r=48000:cl=stereo:d={audio}","-c:v","libx264","-c:a","aac",str(src)],check=True)
    actual = probe_media(src).duration_seconds
    assert abs(actual-duration) < .05
    ok, errors, plan = validate_editing_plan(await reel(actual), {"src":actual})
    assert ok, errors
    assert plan.target_duration_seconds == 15
    assert abs(plan.expected_duration_seconds-min(15,duration)) < .05
    render = execute_editing_plan(plan, {"src":(src,"video",{})},tmp_path/"work",out)
    assert abs(render.duration_seconds-min(15,duration)) < .1
    assert inspect_rendered_video(out,plan).passed
    if duration < 15:
        full = await reel(15)
        assert any(i["code"] == "unexpected_duration_truncation"
                   for i in inspect_rendered_video(out,full).issues)


@pytest.mark.asyncio
async def test_revision_recalculates_overlap(tmp_path):
    plan = await reel(15)
    plan.operations = [TrimOperation(source_id="src", start_seconds=i, end_seconds=i+4,
                                    speed=2 if i == 0 else 1) for i in (0,4,8)]
    plan.operations.append(TransitionOperation(between_clip_index=1,duration_seconds=.4))
    ok, errors, plan = validate_editing_plan(plan, {"src":15})
    assert ok, errors
    assert plan.expected_duration_seconds == 9.6
    src = tmp_path/"src.mp4"
    subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i",
                    "testsrc2=s=180x320:r=30:d=15","-c:v","libx264",str(src)],check=True)
    render = execute_editing_plan(plan, {"src":(src,"video",{})}, tmp_path/"work", tmp_path/"out.mp4")
    assert abs(render.duration_seconds-9.6)<.15
