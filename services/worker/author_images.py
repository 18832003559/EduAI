from io import BytesIO
from PIL import Image
from services.api.db import fail
from packages.ai_core import gateway
from .physics_figures import render


def make(spec, models):
    if spec["kind"] == "插画":
        if not models:
            fail(
                "请先在功能模型分配中指定命题插画渠道，需支持 /images/generations 和 b64_json",
                422,
            )
        for model in models:
            try:
                raw, counts = gateway.illustrate(model, spec["prompt"])
                return jpeg(BytesIO(raw)), model, counts
            except Exception:
                continue
        fail("插画生成失败，请检查图像渠道、返回格式及超时设置后重试", 422)
    image = BytesIO()
    render(spec["kind"], spec["n"], image)
    return jpeg(image), None, {}


def jpeg(stream):
    stream.seek(0)
    with Image.open(stream) as img:
        if img.width * img.height > 16000000 or img.format not in (
            "JPEG",
            "PNG",
            "WEBP",
        ):
            raise ValueError("无效图片")
        out = BytesIO()
        img.convert("RGB").save(out, "JPEG", quality=94)
        return out.getvalue()
