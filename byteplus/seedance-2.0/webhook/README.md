# Seedance 2.0 — video generation without polling

> 简体中文版见 [README_CN.md](README_CN.md)（含代码逐段讲解）。

Seedance 2.0 on Ark is an asynchronous, task-based API, on both Volcano Engine and
BytePlus. You do **not** have to poll: the create-task endpoint accepts a `callback_url`,
and Ark POSTs to it as the task progresses.

This example lives under `byteplus/` because that is where it was verified end to end, but
the code runs unmodified against Volcano Engine — set `ARK_PLATFORM=volcengine` and use
that console's key.

## Files

| File | Role |
| --- | --- |
| `platforms.py` | The per-platform differences — base URL + model id — as a single `PLATFORMS` dict, keyed by `ARK_PLATFORM`. |
| `submit_task.py` | Creates one task with a `callback_url`, prints the task ID, exits. Never polls. |
| `webhook_server.py` | FastAPI app receiving the callbacks at `POST /hooks/modelark/{secret}`. |
| `requirements.txt` | `requests`, `fastapi`, `uvicorn`. |

## Run it

```
pip install -r requirements.txt

export ARK_PLATFORM=byteplus     # or: volcengine
export ARK_API_KEY=...           # key from that platform's console — they are not interchangeable
export CALLBACK_SECRET=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')
export CALLBACK_URL="https://your-host.example.com/hooks/modelark/$CALLBACK_SECRET"

uvicorn webhook_server:app --host 0.0.0.0 --port 8000   # on your public host
python submit_task.py
```

`webhook_server.py` reads `ARK_PLATFORM`, `ARK_API_KEY` and `CALLBACK_SECRET`;
`submit_task.py` reads `ARK_PLATFORM`, `ARK_API_KEY` and `CALLBACK_URL`. The secret in
`CALLBACK_URL` must be exactly the `CALLBACK_SECRET` the server was started with — the
server 404s any other path.

The server must be reachable from the public internet for the callback to arrive; for local
development, put a tunnel in front of it and use the tunnel's https URL.

## What the example submits

`submit()` in `submit_task.py` sends a text-to-video request with these hardcoded settings —
edit them in place:

| Field | Value | Note |
| --- | --- | --- |
| `ratio` | `16:9` | |
| `resolution` | `1080p` | |
| `duration` | `5` | seconds |
| `generate_audio` | `true` | |
| `watermark` | `false` | |
| `execution_expires_after` | `3600` | seconds; on expiry you get a terminal `expired` callback |

It also accepts an optional `first_frame_url` argument, which appends an `image_url` content
part with `"role": "first_frame"` to condition generation on a starting image. The
`__main__` block calls `submit()` with a prompt only.

Two things the request does deliberately, both explained below: it validates `CALLBACK_URL`
client-side, and it sends an `X-Client-Request-Id` idempotency key so a retried POST cannot
create a second billed generation.

## Volcano Engine vs BytePlus

Seedance 2.0 ships on two separate Ark deployments — Volcano Engine (火山引擎, mainland
China) and BytePlus (international). They speak the **same API**: same paths, same request
and response shapes, same callback behaviour, same sharp edges. What differs is entirely
*setup*, and all three of these must be changed together — `platforms.py` keeps them in one
place, selected by `ARK_PLATFORM`.

|                | Volcano Engine                          | BytePlus                                       |
| -------------- | --------------------------------------- | ---------------------------------------------- |
| Base URL       | `https://ark.cn-beijing.volces.com/api/v3` | `https://ark.ap-southeast.bytepluses.com/api/v3` |
| **Model id**   | `doubao-seedance-2-0-260128`            | `dreamina-seedance-2-0-260128`                 |
| API key        | Volcano console                          | BytePlus console                               |
| `video_url` host | `…tos-cn-beijing.volces.com`           | `…tos-ap-southeast-1.volces.com`               |

**The model id is the trap.** It is not a naming cosmetic — the platforms are strictly
partitioned, and each returns `InvalidEndpointOrModel.NotFound` (HTTP 404) for the other's
id. `doubao-*` does not exist on BytePlus; `dreamina-*` does not exist on Volcano. Sending a
BytePlus request to the right URL with the right key but the Volcano model id fails, and vice
versa.

**Keys are not interchangeable either.** Both are `ark-…` strings and look identical, but
each platform returns `401` for the other's key.

Everything else in this README — the callback semantics, both sharp edges, the missing
signature, the 24-hour `video_url` expiry — was observed to behave **identically on both**.
Notably, neither platform echoes `callback_url` in the retrieve response, and both silently
ignore unknown top-level fields.

## How the callback behaves

The task is created with `POST {base_url}/contents/generations/tasks`, carrying
`callback_url`. Ark then POSTs to *your* URL; nothing here ever calls the retrieve endpoint
on a timer.

- ModelArk POSTs on **every status change**, not only completion. Expect `queued` and
  `running` deliveries before the terminal one — filter for `succeeded` / `failed` /
  `expired` (and `cancelled`).
- The callback body has the **same shape as the "Retrieve a video generation task"
  response**, so `content.video_url` arrives in the payload itself.
- **Ack within 5 seconds**, or ModelArk retries **up to 3 times**. Do slow work (like
  downloading the video) out of band, and make handlers idempotent — duplicate
  deliveries are normal.
- `expired` is a real terminal state, governed by `execution_expires_after`
  (default 172800s). Set it low enough that a stuck task tells you.
- `content.video_url` is **deleted after 24 hours**. Copy it to your own storage.

## Two sharp edges (verified against the live BytePlus API)

1. **`callback_url` is not validated.** Posting `"callback_url": "not-a-valid-url"`
   returns `200` with a task ID. The task then runs and bills, and the result is never
   delivered anywhere. `submit_task.py` validates the URL client-side for this reason.
2. **`callback_url` is not echoed in the retrieve response.** There is no way to ask the
   API "was a callback registered for this task?" — so a typo'd URL is invisible until
   the result never shows up. Get it right at submit time.

These compound, because **the API silently ignores unknown top-level fields**: a request
carrying `"this_key_is_nonsense": "zzz"` is accepted exactly as if it were absent. So a
misspelled `"callback_urI"` is not an error, is not echoed back, and is indistinguishable
from a correctly registered callback — right up until the result never arrives. There is no
API-side way to detect this. Spell it right.

## Security: there is no callback signature

There is **no HMAC, signature header, or shared secret** on the callback request — nothing
authenticates that a POST genuinely came from ModelArk. Confirmed by inspecting a live
BytePlus delivery: the only headers sent are `content-type`, `content-length`,
`accept-encoding`, `host`, and `user-agent: Go-http-client/2.0`. `webhook_server.py`
compensates two ways:

- The callback URL carries an unguessable secret path segment.
- The payload is treated only as a *"go look now"* nudge: the handler re-fetches the task
  from the Retrieve API and acts on that. A forged POST costs one wasted read and can
  never inject a fake `succeeded` with an attacker-controlled video URL.

If you'd rather trust the payload directly, drop the `fetch_task` call — but not in
production.

## Verification status on BytePlus

Two live 480p/5s tasks against `ark.ap-southeast.bytepluses.com` with
`dreamina-seedance-2-0-260128`. **Confirmed:**

- Callbacks fire on BytePlus at all, and on **every** status change: `queued` and `running`
  arrived within a second of submit, `succeeded` at +43s. The `queued`/`running` bodies carry
  **no `content` key** — only the terminal one does, so the `TERMINAL` filter is load-bearing.
- The callback body has **exactly** the same keys as the retrieve response (compared
  field-by-field), and `content.video_url` is present in the payload itself.
- `video_url` is a presigned TOS URL with `X-Tos-Expires=86400` — the 24-hour expiry is real.
- Both sharp edges above, and the absence of any signature header.
- A task submitted with `"callback_url": "not-a-valid-url"` still generated successfully and
  billed the same `50638` completion tokens as the good one. It just delivered nothing.

**Not tested, still taken from the docs — do not treat as verified:** the 5-second ack
window and 3 retries; the `expired` terminal state; and the `409 InvalidAction.RunningTaskDeletion`
cancellation behaviour below. Each needs a deliberately-failing endpoint or a stuck task to
exercise, which costs a billed generation apiece.

**Cross-platform.** The model-id 404 and the key 401 in both directions were checked live
against both deployments. The Volcano side of the callback flow was exercised in earlier
testing against `doubao-seedance-2-0-260128`; the end-to-end callback capture described above
was run on BytePlus.

## Tasks are effectively uncancellable

`DELETE .../tasks/{id}` only works while a task is `queued`. Seedance moves to `running`
within seconds, after which cancellation returns `409 InvalidAction.RunningTaskDeletion`
and the task bills. **Treat every create call as money spent** — there is no cheap probe.
