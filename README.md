# seedance-examples

Runnable Python examples for the **Seedance** line of video generation models — one
self-contained example per (platform, model, usage) combination, each with its own README
and `requirements.txt`.

## Which platform am I on?

ByteDance runs two separate cloud businesses:

| | Volcano Engine (火山引擎) | BytePlus |
| --- | --- | --- |
| Market | Mainland China | International |
| MaaS platform | ModelArk / 方舟 | ModelArk |
| Ark base URL | `https://ark.cn-beijing.volces.com/api/v3` | `https://ark.ap-southeast.bytepluses.com/api/v3` |
| Seedance 2.0 model id | `doubao-seedance-2-0-260128` | `dreamina-seedance-2-0-260128` |

Both host Seedance on ModelArk, and the **API itself is identical** — same paths, same
request and response shapes, same callback behaviour. What differs is the base URL, the
model id, and the API key, and none of the three carries over: each deployment returns
`404 InvalidEndpointOrModel.NotFound` for the other's model id and `401` for the other's
key. That is the single most common source of confusion, so every example here keeps those
values in one file and selects between them with an `ARK_PLATFORM` environment variable.

Seedance is also resold through third parties such as OpenRouter, with their own endpoints
and calling conventions. Those are out of scope for now.

## Repository layout

Examples are nested `platform/model/usage`:

```
byteplus/
  seedance-2.0/
    webhook/          # async task + callback delivery, no polling
volcengine/
  ...
```

- **platform** — `byteplus` or `volcengine`.
- **model** — e.g. `seedance-2.0`, `seedance-2.5`.
- **usage** — how you drive the model: `webhook`, `polling`, `gradio-ui`, `streamlit-ui`, …

Where an example happens to run unmodified on both platforms (as the Seedance 2.0 webhook
one does), it still lives under the platform it was **verified against live**; the twin for
the other platform is added as its own directory rather than left implied.

## Examples

| Example | What it shows | Verified live |
| --- | --- | --- |
| [`byteplus/seedance-2.0/webhook`](byteplus/seedance-2.0/webhook) | Submit an async video generation task with a `callback_url` and receive results by HTTP POST — no polling loop. Includes callback security, the platform-id trap, and the API's sharp edges. | Yes — BytePlus, Seedance 2.0 |

## Roadmap

Planned coverage, roughly in priority order:

- **Platforms** — a Volcano Engine twin for each BytePlus example.
- **Models** — Seedance 2.0 today; Seedance 2.5 next.
- **Usages** —
  - `polling` — the straightforward retrieve-in-a-loop alternative to webhooks, for when
    you cannot expose a public HTTP endpoint.
  - `gradio-ui` / `streamlit-ui` — small UIs demonstrating the editing features
    (first/last frame conditioning, reference images, prompt iteration).

## Conventions

Every example directory is standalone:

- `README.md` — what it does, how to run it, and what was actually verified against the
  live API versus taken from the docs. Some also ship a `README_CN.md` (简体中文).
- `requirements.txt` — install with `pip install -r requirements.txt`.
- Credentials and endpoints come from environment variables — `ARK_PLATFORM`,
  `ARK_API_KEY`, and whatever else that example needs. Nothing is hardcoded, and no keys
  are committed.

## License

[MIT](LICENSE).
