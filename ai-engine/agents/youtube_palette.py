"""Read public preview colours only. Never send a user-supplied URL to HTTP."""
import asyncio
import io
import re

import httpx
from PIL import Image, ImageStat


async def palette(video_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("Invalid YouTube reference ID.")

    async def sample(number):
        try:
            async with client.stream("GET", f"https://i.ytimg.com/vi/{video_id}/{number}.jpg") as response:
                if response.status_code != 200:
                    return None
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 512000:
                        return None
            with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
                if image.width * image.height > 1000000:
                    return None
                image = image.convert("RGB").resize((80,60)).crop((4,11,76,49))
                return ImageStat.Stat(image).mean
        except (OSError, httpx.HTTPError, Image.DecompressionBombError):
            return None

    async with httpx.AsyncClient(timeout=6, follow_redirects=False) as client:
        samples = [s for s in await asyncio.gather(*(sample(i) for i in (1,2,3))) if s]
    if not samples:
        raise ValueError("YouTube previews unavailable. Check the link or attach a reference file.")
    r,g,b = (sum(c)/len(samples) for c in zip(*samples))
    if r-b > 16:
        return "warm"
    if b-r > 16:
        return "cool"
    return "moody" if (r+g+b)/3 < 85 else "natural"
