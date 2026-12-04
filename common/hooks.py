import logging

import httpx

from common.config import settings

log = logging.getLogger("cms.hooks")


def notify_deploy(reason: str) -> None:
    """Avisa a Vercel para reconstruir la landing/blog. Best effort: nunca rompe la petición."""
    if not settings.deploy_hook_url:
        return
    try:
        httpx.post(settings.deploy_hook_url, json={"reason": reason}, timeout=5)
    except httpx.HTTPError:
        log.warning("deploy hook falló (%s)", reason)
