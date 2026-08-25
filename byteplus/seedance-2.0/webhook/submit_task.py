"""Submit a Seedance 2.0 video generation task to Ark (Volcano Engine or BytePlus).

The task is asynchronous: this returns a task ID immediately. Completion is
delivered to `callback_url` as an HTTP POST, so nothing here polls.

    export ARK_PLATFORM=byteplus          # or: volcengine
    export ARK_API_KEY=...                # from that platform's console; not interchangeable
    export CALLBACK_URL=https://example.com/hooks/modelark/<shared-secret>
    python submit_task.py
"""

import os
import sys
import uuid

import requests

from platforms import PLATFORMS

PLATFORM = os.environ.get("ARK_PLATFORM", "byteplus")
if PLATFORM not in PLATFORMS:
    raise SystemExit(f"ARK_PLATFORM must be one of {sorted(PLATFORMS)}, got {PLATFORM!r}")

# BASE_URL *and* MODEL both differ per platform, and the two are not
# interchangeable: each platform returns InvalidEndpointOrModel.NotFound for the
# other's model id. See README "Volcano Engine vs BytePlus".
BASE_URL = PLATFORMS[PLATFORM]["base_url"]
MODEL = PLATFORMS[PLATFORM]["model"]

API_KEY = os.environ["ARK_API_KEY"]
CALLBACK_URL = os.environ["CALLBACK_URL"]


def submit(prompt: str, first_frame_url: str | None = None) -> str:
    content: list[dict] = [{"type": "text", "text": prompt}]
    if first_frame_url:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": first_frame_url},
                "role": "first_frame",
            }
        )

    # The API does NOT validate callback_url: a malformed or unreachable value is
    # accepted, the task runs and bills, and the result is simply never delivered.
    # Fail loudly here instead.
    if not CALLBACK_URL.startswith("https://"):
        raise ValueError(f"callback_url must be an https URL, got: {CALLBACK_URL!r}")

    body = {
        "model": MODEL,
        "content": content,
        "callback_url": CALLBACK_URL,
        "ratio": "16:9",
        "resolution": "1080p",
        "duration": 5,
        "generate_audio": True,
        "watermark": False,
        # Terminal 'expired' callback fires if the task outlives this (seconds).
        "execution_expires_after": 3600,
    }

    resp = requests.post(
        f"{BASE_URL}/contents/generations/tasks",
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
            # Guards against a retried POST creating a second billed generation.
            "X-Client-Request-Id": str(uuid.uuid4()),
        },
        json=body,
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["id"]


if __name__ == "__main__":
    task_id = submit(
        prompt=(
            "A slow dolly-in on a steaming cup of coffee on a wooden table by a "
            "rain-streaked window, warm morning light, shallow depth of field."
        )
    )
    # Persist this against your own job record before returning to the caller:
    # the callback arrives keyed on this ID and may land before you commit.
    print(f"task_id={task_id}", file=sys.stderr)
    print(task_id)
