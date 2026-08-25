# Seedance 2.0 —— 无需轮询的视频生成

> 本文是 [README.md](README.md) 的简体中文版，并对代码做了逐段讲解。

Seedance 2.0 的视频生成接口是**异步任务式**的：调用创建接口后立即返回一个任务 ID，视频本身要过几十秒才生成好。
常见做法是拿着任务 ID 反复轮询「查询任务」接口，但这没有必要——创建任务时可以传一个 `callback_url`，
平台会在任务状态变化时主动 POST 通知你。本项目演示的就是这条回调链路。

本例放在仓库的 `byteplus/` 目录下，是因为完整链路是在 BytePlus 上实测跑通的；
代码本身**不用改**也能跑在火山引擎上——把 `ARK_PLATFORM` 设成 `volcengine`，换成火山引擎控制台的 Key 即可。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `platforms.py` | 两个平台的差异（Base URL + 模型 ID）集中成一个 `PLATFORMS` 字典，用 `ARK_PLATFORM` 选择。 |
| `submit_task.py` | 带 `callback_url` 创建一个任务，打印任务 ID 后退出，**不做任何轮询**。 |
| `webhook_server.py` | FastAPI 服务，在 `POST /hooks/modelark/{secret}` 接收回调。 |
| `requirements.txt` | `requests`、`fastapi`、`uvicorn`。 |

## 运行方式

```
pip install -r requirements.txt

export ARK_PLATFORM=byteplus     # 或 volcengine
export ARK_API_KEY=...           # 对应平台控制台的 Key，两个平台不通用
export CALLBACK_SECRET=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')
export CALLBACK_URL="https://your-host.example.com/hooks/modelark/$CALLBACK_SECRET"

uvicorn webhook_server:app --host 0.0.0.0 --port 8000   # 跑在公网可访问的机器上
python submit_task.py
```

`webhook_server.py` 读取 `ARK_PLATFORM`、`ARK_API_KEY`、`CALLBACK_SECRET`；
`submit_task.py` 读取 `ARK_PLATFORM`、`ARK_API_KEY`、`CALLBACK_URL`。
`CALLBACK_URL` 末尾的那段 secret 必须和启动服务时的 `CALLBACK_SECRET` 完全一致，否则服务端直接返回 404。

服务必须**公网可达**，回调才能送到；本地开发时可以用内网穿透工具，把隧道给出的 https 地址填进 `CALLBACK_URL`。

## 本例提交的任务参数

`submit_task.py` 里的 `submit()` 发的是一个文生视频请求，以下参数是写死的，按需自行修改：

| 字段 | 取值 | 说明 |
| --- | --- | --- |
| `ratio` | `16:9` | 画面比例 |
| `resolution` | `1080p` | 分辨率 |
| `duration` | `5` | 时长（秒） |
| `generate_audio` | `true` | 生成音频 |
| `watermark` | `false` | 不加水印 |
| `execution_expires_after` | `3600` | 任务超时时间（秒），超时会收到一个 `expired` 终态回调 |

`submit()` 还有一个可选参数 `first_frame_url`：传了之后会往 `content` 里追加一个
`"role": "first_frame"` 的 `image_url`，也就是图生视频（用首帧图片来约束生成）。
`__main__` 里只传了 prompt，没有传首帧。

## 火山引擎 与 BytePlus 的区别

Seedance 2.0 部署在两套独立的方舟（Ark）环境上：**火山引擎**（国内）和 **BytePlus**（海外）。
两者的 **API 完全一致**——路径、请求体、响应体、回调行为、下面提到的各种坑，全都一样。
不同的只有「配置」，而且下面三项**必须一起改**。`platforms.py` 把它们收敛到一处，用 `ARK_PLATFORM` 切换。

|                  | 火山引擎                                    | BytePlus                                         |
| ---------------- | ------------------------------------------- | ------------------------------------------------ |
| Base URL         | `https://ark.cn-beijing.volces.com/api/v3`  | `https://ark.ap-southeast.bytepluses.com/api/v3` |
| **模型 ID**      | `doubao-seedance-2-0-260128`                | `dreamina-seedance-2-0-260128`                   |
| API Key          | 火山引擎控制台                              | BytePlus 控制台                                  |
| `video_url` 域名 | `…tos-cn-beijing.volces.com`                | `…tos-ap-southeast-1.volces.com`                 |

**最容易踩的坑是模型 ID。** 这不只是命名风格不同：两个平台是严格隔离的，用对方的模型 ID 会直接返回
`InvalidEndpointOrModel.NotFound`（HTTP 404）。`doubao-*` 在 BytePlus 上不存在，`dreamina-*` 在火山引擎上也不存在。
就算 URL 和 Key 都对，模型 ID 用错了照样失败。

**Key 也不通用。** 两边都是 `ark-…` 开头、长得一模一样，但拿去对方平台调用会返回 `401`。

## 代码讲解

### `platforms.py`

只是一张表，把「Base URL + 模型 ID」这组必须同时改的配置绑在一起，避免只改了一个而漏掉另一个：

```python
PLATFORMS = {
    "byteplus":   {"base_url": "https://ark.ap-southeast.bytepluses.com/api/v3",
                   "model": "dreamina-seedance-2-0-260128"},
    "volcengine": {"base_url": "https://ark.cn-beijing.volces.com/api/v3",
                   "model": "doubao-seedance-2-0-260128"},
}
```

### `submit_task.py`

创建任务并返回任务 ID，**不轮询**。几个关键点：

- **客户端自己校验 `callback_url`。** 接口本身不校验这个字段（见下文「两个坑」），
  所以这里主动拦一道，只允许 `https://` 开头，宁可在本地报错，也不要让任务白跑白花钱。
- **`X-Client-Request-Id`（幂等键）。** 万一请求超时重发，避免重复创建、重复计费。
- **`execution_expires_after`。** 任务超时时间（秒）。设小一点，任务卡住时才会有一个
  `expired` 的终态回调告诉你，而不是无声无息地悬着。
- 打印出来的任务 ID **要先落库再返回给上层**：回调可能比你写数据库还快到。

### `webhook_server.py`

接收回调。有三处设计是刻意为之：

1. **过滤非终态。** 平台在**每次状态变化**时都会回调，`queued`、`running` 也会推。
   只有终态（`succeeded` / `failed` / `expired` / `cancelled`）才需要处理。
   实测中 `queued` / `running` 的回调体里**根本没有 `content` 字段**，
   所以这个过滤不是优化，而是必须的——否则取 `content["video_url"]` 会直接 `KeyError`。

2. **不信任回调内容，回头再查一次接口。** 回调请求**没有任何签名**，谁都能伪造一个 POST 过来。
   所以这里只把回调当成一个「去看一眼」的信号：拿到任务 ID 后，用 `fetch_task()` 重新从接口读取任务真实状态，
   只认接口返回的结果。伪造的 POST 最多让你多读一次接口，不可能把一个假的 `succeeded`
   和攻击者控制的视频地址塞进你的系统。

3. **5 秒内返回 200。** 超时平台会重试（最多 3 次），所以处理函数必须快：
   下载视频这种慢活儿要丢到队列里异步做，不能卡在这里。同时因为重试和重复投递是常态，
   `handle_success()` 必须**幂等**。

另外，回调 URL 里带了一段**不可猜测的随机 secret**（`/hooks/modelark/{secret}`），
路径对不上直接 404 —— 在没有签名机制的前提下，这是第一道门。

## 两个坑（已在 BytePlus 线上实测）

1. **`callback_url` 不做任何校验。** 传 `"callback_url": "not-a-valid-url"` 照样返回 `200` 和任务 ID，
   任务照常执行、照常计费，只是结果永远不会送到任何地方。`submit_task.py` 因此在本地先校验一遍。
2. **`callback_url` 不会在查询接口里回显。** 你没有办法反过来问接口「这个任务到底登记了回调没有？」——
   URL 写错了是**看不出来的**，只能等到结果一直不来才发现。所以提交时就必须写对。

这两点叠加起来更危险，因为**接口会静默忽略未知字段**：请求里带一个 `"this_key_is_nonsense": "zzz"`，
接口的反应和完全没传一样。也就是说，把 `callback_url` 拼错成 `callback_urI`，
既不报错、也不回显、和正确登记了回调**完全无法区分**——直到结果永远不来。
接口层面没有任何办法能检测出这一点，只能自己写对。

## 安全：回调没有签名

回调请求**没有 HMAC、没有签名头、没有共享密钥**，没有任何东西能证明这个 POST 真的来自平台。
实测抓到的 BytePlus 回调请求头只有：`content-type`、`content-length`、`accept-encoding`、
`host`、`user-agent: Go-http-client/2.0`。

`webhook_server.py` 用两招来弥补：

- 回调 URL 里带一段不可猜测的 secret 路径。
- 回调内容只当「去看一眼」的提示，真正的状态以重新查询接口的结果为准。

如果你想直接信任回调内容，可以把 `fetch_task()` 去掉——但**别在生产环境这么做**。

## 其他要点

- **`content.video_url` 24 小时后失效。** 实测该地址是带 `X-Tos-Expires=86400` 的预签名 URL。
  务必转存到自己的对象存储，不要直接把它发给终端用户。
- **任务基本上无法取消。** `DELETE .../tasks/{id}` 只在 `queued` 状态下有效，
  而 Seedance 几秒内就会进入 `running`，之后取消会返回 `409 InvalidAction.RunningTaskDeletion`，
  并且照常计费。**每一次创建调用都等于花钱，没有便宜的试探手段。**

## 验证情况

在 BytePlus 上用 `dreamina-seedance-2-0-260128` 跑了两个 480p / 5 秒的真实任务。**已确认：**

- 回调在 BytePlus 上确实可用，且**每次状态变化都会推**：`queued`、`running` 在提交后 1 秒内到达，
  `succeeded` 在 +43 秒到达；`queued` / `running` 的回调体里没有 `content` 字段。
- 回调体的字段和查询接口的返回**逐个字段完全一致**，`content.video_url` 直接就在回调内容里。
- `video_url` 的 `X-Tos-Expires=86400`，24 小时失效属实。
- 上面两个坑，以及「没有签名头」，均已确认。
- 那个故意写错 `callback_url` 的任务**照样生成成功**，计费 token 数（`50638`）和正常任务一模一样，
  只是结果没有送到任何地方。

**以下仍来自文档，尚未实测，请勿当作已验证：** 5 秒 ACK 窗口与 3 次重试、`expired` 终态、
以及上面提到的 `409` 取消行为。这几项都需要一个「故意失败的回调端点」或一个「卡住的任务」才能触发，
每验证一项都要再花一次生成的钱。

**跨平台部分：** 模型 ID 互相 404、Key 互相 401，均已在两个平台上实测确认。
火山引擎侧的回调链路在更早的测试中用 `doubao-seedance-2-0-260128` 跑通过；
上面那次完整的回调抓包是在 BytePlus 上做的。
