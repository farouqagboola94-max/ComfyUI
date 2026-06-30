import asyncio
import io
import time
from typing import Optional

import aiohttp
import numpy as np
import torch
from PIL import Image
from typing_extensions import override

from comfy_api.latest import IO, ComfyExtension
from comfy_api_nodes.util import download_url_to_video_output, upload_images_to_comfyapi

HIGGSFIELD_API_BASE = "https://api.higgsfield.ai/v1"
IMAGE_POLL_INTERVAL = 2
VIDEO_POLL_INTERVAL = 5
IMAGE_GENERATION_TIMEOUT = 120
VIDEO_GENERATION_TIMEOUT = 300


def _auth_headers(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def _extract_output_url(result: dict) -> str:
    """Find the output media URL from various Higgsfield response shapes."""
    for key in ("outputs", "medias", "results", "images", "videos"):
        items = result.get(key) or []
        if items:
            item = items[0]
            if isinstance(item, dict):
                url = item.get("url") or item.get("download_url") or item.get("src", "")
                if url:
                    return url
            elif isinstance(item, str):
                return item
    if "url" in result:
        return result["url"]
    raise Exception(f"Could not find output URL in Higgsfield response: {result}")


async def _submit_and_poll(
    api_key: str,
    endpoint: str,
    payload: dict,
    timeout: int,
    poll_interval: int,
) -> dict:
    headers = _auth_headers(api_key)
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{HIGGSFIELD_API_BASE}/{endpoint}", json=payload, headers=headers
        ) as resp:
            if resp.status not in (200, 201, 202):
                text = await resp.text()
                raise Exception(f"Higgsfield API error {resp.status}: {text}")
            result = await resp.json()

        job_id = result.get("id") or result.get("job_id")
        if not job_id:
            return result

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            await asyncio.sleep(poll_interval)
            async with session.get(
                f"{HIGGSFIELD_API_BASE}/generations/{job_id}", headers=headers
            ) as resp:
                data = await resp.json()
            status = data.get("status", "")
            if status in ("completed", "done", "success"):
                return data
            if status in ("failed", "error", "cancelled"):
                raise Exception(f"Higgsfield generation failed: {data.get('error', 'Unknown error')}")

    raise Exception(f"Higgsfield generation timed out after {timeout}s")


async def _url_to_image_tensor(url: str) -> torch.Tensor:
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as resp:
            img_bytes = await resp.read()
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    arr = np.array(img).astype(np.float32) / 255.0
    return torch.from_numpy(arr).unsqueeze(0)  # [1, H, W, 3]


class HiggsfieldTextToImageNode(IO.ComfyNode):
    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="HiggsfieldTextToImageNode",
            display_name="Higgsfield Text to Image",
            category="higgsfield/image",
            description=(
                "Generate images from a text prompt using Higgsfield AI. "
                "Requires a Higgsfield API key (higgsfield.ai)."
            ),
            inputs=[
                IO.String.Input(
                    "api_key",
                    tooltip="Your Higgsfield API key from higgsfield.ai",
                ),
                IO.String.Input(
                    "prompt",
                    multiline=True,
                    default="",
                    tooltip="Text prompt describing the image to generate",
                ),
                IO.Combo.Input(
                    "model",
                    options=["soul_2", "recraft_v4_1", "soul_location", "nano_banana_pro"],
                    default="soul_2",
                    tooltip="soul_2: portraits/UGC/fashion; recraft_v4_1: illustrations/logos; soul_location: environments; nano_banana_pro: 4K/text/diagrams",
                ),
                IO.Combo.Input(
                    "aspect_ratio",
                    options=["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"],
                    default="1:1",
                    tooltip="Output image aspect ratio",
                ),
                IO.Int.Input(
                    "seed",
                    default=0,
                    min=0,
                    max=0xFFFFFFFFFFFFFFFF,
                    step=1,
                    control_after_generate=True,
                    optional=True,
                ),
            ],
            outputs=[IO.Image.Output()],
            is_api_node=True,
        )

    @classmethod
    async def execute(
        cls,
        api_key: str,
        prompt: str,
        model: str = "soul_2",
        aspect_ratio: str = "1:1",
        seed: int = 0,
    ) -> IO.NodeOutput:
        if not api_key:
            raise ValueError("Higgsfield API key is required")
        if not prompt:
            raise ValueError("Prompt is required")

        payload = {
            "model": model,
            "prompt": prompt,
            "params": {"aspect_ratio": aspect_ratio, "count": 1},
        }
        result = await _submit_and_poll(
            api_key, "generations/image", payload,
            IMAGE_GENERATION_TIMEOUT, IMAGE_POLL_INTERVAL,
        )
        url = _extract_output_url(result)
        tensor = await _url_to_image_tensor(url)
        return IO.NodeOutput(tensor)


class HiggsfieldTextToVideoNode(IO.ComfyNode):
    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="HiggsfieldTextToVideoNode",
            display_name="Higgsfield Text to Video",
            category="higgsfield/video",
            description=(
                "Generate video from a text prompt using Higgsfield AI. "
                "Requires a Higgsfield API key (higgsfield.ai)."
            ),
            inputs=[
                IO.String.Input(
                    "api_key",
                    tooltip="Your Higgsfield API key from higgsfield.ai",
                ),
                IO.String.Input(
                    "prompt",
                    multiline=True,
                    default="",
                    tooltip="Text prompt describing the video to generate",
                ),
                IO.Combo.Input(
                    "model",
                    options=["kling3_0_turbo", "kling3_0", "seedance_2_0"],
                    default="kling3_0_turbo",
                    tooltip="kling3_0_turbo: fast text-to-video; kling3_0: cinematic multi-shot with audio; seedance_2_0: reference-consistent identity",
                ),
                IO.Combo.Input(
                    "aspect_ratio",
                    options=["16:9", "9:16", "1:1"],
                    default="16:9",
                    tooltip="Output video aspect ratio",
                ),
                IO.Combo.Input(
                    "duration",
                    options=[3, 5, 10],
                    default=5,
                    tooltip="Video duration in seconds",
                ),
                IO.Int.Input(
                    "seed",
                    default=0,
                    min=0,
                    max=0xFFFFFFFFFFFFFFFF,
                    step=1,
                    control_after_generate=True,
                    optional=True,
                ),
            ],
            outputs=[IO.Video.Output()],
            is_api_node=True,
        )

    @classmethod
    async def execute(
        cls,
        api_key: str,
        prompt: str,
        model: str = "kling3_0_turbo",
        aspect_ratio: str = "16:9",
        duration: int = 5,
        seed: int = 0,
    ) -> IO.NodeOutput:
        if not api_key:
            raise ValueError("Higgsfield API key is required")
        if not prompt:
            raise ValueError("Prompt is required")

        payload = {
            "model": model,
            "prompt": prompt,
            "params": {"aspect_ratio": aspect_ratio, "duration": duration},
        }
        result = await _submit_and_poll(
            api_key, "generations/video", payload,
            VIDEO_GENERATION_TIMEOUT, VIDEO_POLL_INTERVAL,
        )
        url = _extract_output_url(result)
        video = await download_url_to_video_output(url)
        return IO.NodeOutput(video)


class HiggsfieldImageToVideoNode(IO.ComfyNode):
    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="HiggsfieldImageToVideoNode",
            display_name="Higgsfield Image to Video",
            category="higgsfield/video",
            description=(
                "Animate a start-frame image into video using Higgsfield AI. "
                "Requires a Higgsfield API key (higgsfield.ai)."
            ),
            inputs=[
                IO.String.Input(
                    "api_key",
                    tooltip="Your Higgsfield API key from higgsfield.ai",
                ),
                IO.Image.Input(
                    "image",
                    tooltip="Start frame image to animate",
                ),
                IO.String.Input(
                    "prompt",
                    multiline=True,
                    default="",
                    tooltip="Optional text prompt to guide the animation",
                    optional=True,
                ),
                IO.Combo.Input(
                    "model",
                    options=["kling3_0_turbo", "kling3_0", "seedance_2_0"],
                    default="kling3_0_turbo",
                    tooltip="Video generation model",
                ),
                IO.Combo.Input(
                    "aspect_ratio",
                    options=["16:9", "9:16", "1:1"],
                    default="16:9",
                ),
                IO.Combo.Input(
                    "duration",
                    options=[3, 5, 10],
                    default=5,
                ),
                IO.Int.Input(
                    "seed",
                    default=0,
                    min=0,
                    max=0xFFFFFFFFFFFFFFFF,
                    step=1,
                    control_after_generate=True,
                    optional=True,
                ),
            ],
            hidden=[IO.Hidden.unique_id],
            outputs=[IO.Video.Output()],
            is_api_node=True,
        )

    @classmethod
    async def execute(
        cls,
        api_key: str,
        image: torch.Tensor,
        prompt: str = "",
        model: str = "kling3_0_turbo",
        aspect_ratio: str = "16:9",
        duration: int = 5,
        seed: int = 0,
    ) -> IO.NodeOutput:
        if not api_key:
            raise ValueError("Higgsfield API key is required")

        image_url = (await upload_images_to_comfyapi(cls, image, max_images=1))[0]

        payload = {
            "model": model,
            "prompt": prompt,
            "params": {"aspect_ratio": aspect_ratio, "duration": duration},
            "medias": [{"role": "start_image", "value": image_url}],
        }
        result = await _submit_and_poll(
            api_key, "generations/video", payload,
            VIDEO_GENERATION_TIMEOUT, VIDEO_POLL_INTERVAL,
        )
        url = _extract_output_url(result)
        video = await download_url_to_video_output(url)
        return IO.NodeOutput(video)


class HiggsfieldExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[IO.ComfyNode]]:
        return [
            HiggsfieldTextToImageNode,
            HiggsfieldTextToVideoNode,
            HiggsfieldImageToVideoNode,
        ]


async def comfy_entrypoint() -> HiggsfieldExtension:
    return HiggsfieldExtension()
