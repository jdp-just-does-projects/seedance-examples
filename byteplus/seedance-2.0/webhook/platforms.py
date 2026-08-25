"""Seedance 2.0 ships on two separate Ark deployments.

They speak the same API, but the base URL, the model id, and the API key are all
per-platform, and none of the three carries over. Verified live: each platform
returns InvalidEndpointOrModel.NotFound for the other's model id, and each
returns 401 for the other's key.
"""

PLATFORMS = {
    "byteplus": {
        "base_url": "https://ark.ap-southeast.bytepluses.com/api/v3",
        "model": "dreamina-seedance-2-0-260128",
    },
    "volcengine": {
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seedance-2-0-260128",
    },
}
