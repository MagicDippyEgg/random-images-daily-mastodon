import os
import io
import time
import random
import datetime
import requests
from PIL import Image
from mastodon import Mastodon, MastodonError


# ---------------- CONFIG ---------------- #

common_resolutions = [
    (1920, 1080),
    (1280, 720),
    (1600, 900),
    (2560, 1440),

    (800, 800),
    (1080, 1080),
    (1200, 1200),

    (1024, 768),
    (800, 600),
    (1440, 1080),

    (1080, 720),
    (1200, 800),

    (1080, 1920),
    (720, 1280),

    (600, 800),
    (768, 1024),

    (1080, 1350)
]

PICSUM_BASE = "https://picsum.photos"

MAX_BYTES = 1_000_000
TARGET_MAX_BYTES = 950_000


# ---------------- IMAGE DOWNLOAD ---------------- #

def download_random_picsum(width: int, height: int, retries: int = 3):
    url = f"{PICSUM_BASE}/{width}/{height}"

    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, timeout=30, allow_redirects=True)
            resp.raise_for_status()
            return resp.content, resp.url

        except requests.RequestException as e:
            if attempt == retries:
                raise RuntimeError(f"Failed to download image: {e}")

            # Exponential backoff: waits 2s, 4s, 6s...
            print(f"Download attempt {attempt + 1} failed: {e}. Retrying...")
            time.sleep(2 * (attempt + 1))


# ---------------- IMAGE PROCESSING ---------------- #

def compress_image(img_bytes: bytes, width: int, height: int) -> bytes:
    img = Image.open(io.BytesIO(img_bytes))
    img = img.convert("RGB")

    if img.size != (width, height):
        img = img.resize((width, height), Image.LANCZOS)

    qualities = [95, 90, 85, 80, 75, 70, 65, 60, 55]

    for q in qualities:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=q, optimize=True, progressive=True)
        data = buf.getvalue()
        if len(data) <= TARGET_MAX_BYTES:
            return data

    # fallback: downscale
    scale = 0.9
    for _ in range(5):
        new_size = (int(width * scale), int(height * scale))
        resized = img.resize(new_size, Image.LANCZOS)

        for q in [80, 70, 60, 50]:
            buf = io.BytesIO()
            resized.save(buf, format="JPEG", quality=q, optimize=True)
            data = buf.getvalue()
            if len(data) <= TARGET_MAX_BYTES:
                return data

        scale *= 0.9

    raise RuntimeError("Could not compress image under limit")


# ---------------- MASTODON POSTING ---------------- #

def post_to_mastodon(mastodon: Mastodon, text: str, image_bytes: bytes, alt_text: str, visibility: str, language: str):
    try:
        media = mastodon.media_post(
            media_file=io.BytesIO(image_bytes),
            mime_type="image/jpeg",
            description=alt_text
        )

        mastodon.status_post(
            status=text,
            media_ids=[media["id"]],
            visibility=visibility,
            language=language
        )

    except MastodonError as e:
        raise RuntimeError(f"Mastodon API error: {e}") from e


# ---------------- MAIN ---------------- #

def main():
    base_url = os.environ.get("MASTODON_BASE_URL", "").strip()
    access_token = os.environ.get("MASTODON_ACCESS_TOKEN", "").strip()

    visibility = os.environ.get("MASTODON_VISIBILITY", "public").strip().lower()
    language = os.environ.get("MASTODON_LANGUAGE", "en").strip()

    if not base_url or not access_token:
        raise RuntimeError("Missing MASTODON_BASE_URL or MASTODON_ACCESS_TOKEN")

    if visibility not in {"public", "unlisted", "private", "direct"}:
        raise RuntimeError("MASTODON_VISIBILITY must be one of: public, unlisted, private, direct")

    width, height = random.choice(common_resolutions)

    raw_img, source_url = download_random_picsum(width, height)
    final_img = compress_image(raw_img, width, height)

    if len(final_img) > MAX_BYTES:
        raise RuntimeError("Image still too large after compression")

    mastodon = Mastodon(
        access_token=access_token,
        api_base_url=base_url
    )

    date = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d")

    text = f"Daily random image {date}\n{width}x{height}\nSource: {source_url}"
    alt = f"Random image at {width} by {height} resolution."

    post_to_mastodon(mastodon, text, final_img, alt, visibility, language)

    print("Posted successfully:", width, height, len(final_img), "bytes", "visibility:", visibility)


if __name__ == "__main__":
    main()