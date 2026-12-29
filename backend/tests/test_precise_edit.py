import pytest
from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_ai.agents.creative_director import direct_creative_plan
from av_ai.agents.editing_planner import build_editing_plan
from av_ai.agents.youtube_palette import palette


async def draft(text, prior=None):
    intent = await CommandUnderstandingAgent().parse(text, has_existing_plan=prior is not None, explicit_platform="youtube_video")
    direction = direct_creative_plan(intent=intent, media_analyses=[{}])
    media = [{"id":"clip", "media_type":"video", "duration_seconds":9, "width":640, "height":360}]
    return build_editing_plan("project",intent,direction,media,prior_plan=prior)[0]


@pytest.mark.asyncio
async def test_precision():
    p = await draft("Add only subscribe and bell animation at 2 seconds")
    assert [op.type for op in p.operations] == ["trim","motion_graphic"]
    assert p.operations[-1].items == ["subscribe","bell"]
    assert p.operations[-1].start_seconds == 2
    assert p.operations[0].end_seconds == 9
    q = await draft("remove the bell",p)
    assert q.operations[-1].items == ["subscribe"]
    assert p.operations[-1].items == ["subscribe","bell"]
    r = await draft("Edit like this video without subscribe, no bell, no captions, no music")
    assert [op.type for op in r.operations] == ["trim"]
    with pytest.raises(ValueError):
        await palette("https://example.org")


@pytest.mark.asyncio
async def test_animation_in_final_export(tmp_path):
    import subprocess
    import cv2
    from av_video.rendering.renderer import execute_editing_plan
    p = await draft("Add subscribe and bell at 2 seconds")
    src, out = tmp_path/"src.mp4", tmp_path/"out.mp4"
    subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","color=black:s=640x360:d=9","-pix_fmt","yuv420p",str(src)],check=True)
    result = execute_editing_plan(p, {"clip":(src,"video",{})}, tmp_path/"work", out)
    cap = cv2.VideoCapture(str(out))
    assert abs(cap.get(cv2.CAP_PROP_FRAME_COUNT)/cap.get(cv2.CAP_PROP_FPS)-9)<.1
    def frame(t):
        cap.set(cv2.CAP_PROP_POS_MSEC, t*1000)
        ok, im = cap.read()
        assert ok
        return im
    assert frame(1).max()<15
    assert frame(2.8).max()>160
    assert cv2.absdiff(frame(2.8),frame(3.8)).mean()>.4
    assert frame(6).max()<15
    cap.release()


@pytest.mark.asyncio
async def test_preview_colors(monkeypatch):
    import io
    import httpx
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (120,90), (210,120,50)).save(buf,format="JPEG")
    def respond(request):
        assert request.url.host == "i.ytimg.com"
        return httpx.Response(200,content=buf.getvalue())
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw: client(transport=httpx.MockTransport(respond),**kw))
    assert await palette("abcdefghijk") == "warm"
