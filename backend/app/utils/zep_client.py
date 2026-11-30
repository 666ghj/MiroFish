"""Create Zep clients with an optional outbound proxy for this service."""

import httpx
from zep_cloud.client import Zep

from ..config import Config


def create_zep_client(api_key: str) -> Zep:
    if not Config.ZEP_PROXY_URL:
        return Zep(api_key=api_key)

    return Zep(
        api_key=api_key,
        httpx_client=httpx.Client(proxy=Config.ZEP_PROXY_URL, trust_env=False),
    )
