"""Download public question figures outside the import transaction."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import hashlib
import logging
import time
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageOps
from sqlalchemy import select
from .db import DATA, Session, engine, questions, history, files, add, change, one

HOSTS = {"staticzujuan.xkw.com": "/quesimg/", "img.xkw.com": "/dksih/"}


def download(url):
    try:
        if (
            not isinstance(url, str)
            or len(url) > 4096
            or "\\" in url
            or any(ord(c) < 33 for c in url)
        ):
            return None
        parsed = urlsplit("https:" + url if url.startswith("//") else url)
        if (
            parsed.scheme not in ("https", "http")
            or parsed.netloc not in HOSTS
            or not parsed.path.startswith(HOSTS[parsed.netloc])
            or ".." in parsed.path
        ):
            return None
        url = parsed._replace(scheme="https", fragment="").geturl()
        with httpx.Client(
            timeout=5, trust_env=False, follow_redirects=False
        ) as client, client.stream(
            "GET", url, headers={"Accept-Encoding": "identity"}
        ) as response:
            mime = (
                response.headers.get("content-type", "").split(";")[0].strip().lower()
            )
            if (
                response.status_code != 200
                or not (mime.startswith("image/") or mime == "application/octet-stream")
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                return None
            data = BytesIO()
            start = time.monotonic()
            for chunk in response.iter_raw(65536):
                if (
                    data.tell() + len(chunk) > 4 * 1024 * 1024
                    or time.monotonic() - start > 20
                ):
                    return None
                data.write(chunk)
        with Image.open(data, formats=["PNG", "JPEG", "GIF", "WEBP", "BMP"]) as img:
            if img.width * img.height > 20000000:
                return None
            img = ImageOps.exif_transpose(img)
            if "A" in img.getbands() or "transparency" in img.info:
                rgba = img.convert("RGBA")
                img = Image.new("RGB", rgba.size, "white")
                img.paste(rgba, mask=rgba.getchannel("A"))
            out = BytesIO()
            img.convert("RGB").save(out, "JPEG", quality=92)
            return out.getvalue()
    except Exception:
        logging.warning("题图下载或解码失败")
        return None


def store_image(db, u, data, public):
    sha = hashlib.sha256(data).hexdigest()
    path = DATA / sha
    if not path.exists():
        path.write_bytes(data)
    return str(
        add(
            db,
            files,
            org=u["org"],
            owner=u["id"],
            student=None,
            mime="image/jpeg",
            sha=sha,
            name="figure.jpg",
            public=public,
        )
    )


def process_images():
    with Session(engine) as db:
        batch = (
            db.execute(
                select(questions)
                .where(questions.c.public.is_(True), questions.c.state == "importing")
                .order_by(questions.c.id)
                .limit(8)
            )
            .mappings()
            .all()
        )
    if not batch:
        return False
    cache = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for q in batch:
            urls = q["data"]["imageUrls"]
            images = {}
            if len(urls) <= 40:
                missing = [url for url in urls if url not in cache]
                for url, data in zip(missing, pool.map(download, missing)):
                    cache[url] = data
                images = {
                    str(i): cache[url] for i, url in enumerate(urls, 1) if cache[url]
                }
            with Session(engine) as db, db.begin():
                current = one(
                    db,
                    questions,
                    questions.c.id == q["id"],
                    questions.c.version == q["version"],
                    questions.c.state == "importing",
                    lock=True,
                )
                if not current:
                    continue
                h = one(
                    db,
                    history,
                    history.c.question == q["id"],
                    history.c.batch == q["data"]["imageBatch"],
                )
                owner = dict(org=q["org"], id=q["owner"])
                ids = {
                    slot: store_image(db, owner, data, True)
                    for slot, data in images.items()
                }
                incomplete = len(ids) != len(urls) or bool(q["data"].get("unplaced"))
                patch = dict(
                    state="draft" if incomplete else "published",
                    data=dict(q["data"], images=ids, needsImage=incomplete),
                )
                change(db, questions, q["id"], q["version"], **patch)
                change(db, history, h["id"], data=dict(h["data"], **patch))
            if sum(len(v) for v in cache.values() if v) > 16000000:
                cache.clear()
    return True


def run_downloads():
    while True:
        try:
            if not process_images():
                time.sleep(3)
        except Exception as exc:
            logging.warning("题图处理异常 %s", type(exc).__name__)
            time.sleep(5)
