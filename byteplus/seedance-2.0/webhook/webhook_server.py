"""Receives ModelArk video generation callbacks.

ModelArk POSTs here on every task status change. The body is the same shape as
the "Retrieve a video generation task" response. There is no request signature
to verify (see README), so the endpoint is protected by an unguessable path
segment and every payload is re-verified against the API before it is trusted.

    uvicorn webhook_server:app --host 0.0.0.0 --port 8000
"""

import os

import requests
from fastapi import APIRouter, FastAPI, HTTPException, Response

from platforms import PLATFORMS

# Must match the platform the task was submitted to: the re-fetch below reads the
# task back from the same Ark deployment that created it.
BASE_URL = PLATFORMS[os.environ.get("ARK_PLATFORM", "byteplus")]["base_url"]
API_KEY = os.environ["ARK_API_KEY"]
CALLBACK_SECRET = os.environ["CALLBACK_SECRET"]

TERMINAL = {"succeeded", "failed", "expired", "cancelled"}

app = FastAPI()
router = APIRouter()


def fetch_task(task_id: str) -> dict:
    resp = requests.get(
        f"{BASE_URL}/contents/generations/tasks/{task_id}",
        headers={"Authorization": f"Bearer {API_KEY}"},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


@router.post("/hooks/modelark/{secret}")
def on_task_update(secret: str, payload: dict) -> Response:
    if secret != CALLBACK_SECRET:
        raise HTTPException(status_code=404)

    task_id = payload.get("id")
    if not task_id:
        raise HTTPException(status_code=400, detail="missing task id")

    # Non-terminal transitions (queued -> running) also fire. Nothing to do.
    if payload.get("status") not in TERMINAL:
        return Response(status_code=200)

    # The payload is unauthenticated, so re-read the task from the API and act
    # only on that. The callback is treated purely as a "go look now" signal.
    task = fetch_task(task_id)
    status = task["status"]

    if status == "succeeded":
        video_url = task["content"]["video_url"]
        # video_url expires 24h after generation — download to durable storage
        # here rather than handing the ModelArk URL to end users.
        handle_success(task_id, video_url)
    else:
        error = task.get("error") or {}
        handle_failure(task_id, status, error.get("message", ""))

    # Ack within 5s or ModelArk retries the callback up to 3 times, so keep this
    # handler fast: enqueue the download instead of doing it inline if it is slow.
    return Response(status_code=200)


def handle_success(task_id: str, video_url: str) -> None:
    # Must be idempotent: retries and duplicate callbacks are expected.
    print(f"[succeeded] {task_id} {video_url}")


def handle_failure(task_id: str, status: str, message: str) -> None:
    print(f"[{status}] {task_id} {message}")


app.include_router(router)
