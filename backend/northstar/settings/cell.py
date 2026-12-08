"""Settings for a cell: staging and production on AWS (ADR-0010, ADR-0042).

The base settings, behind CloudFront and an application load balancer. Endpoints come from the task definition and
secrets from Secrets Manager, both as environment variables; nothing here is specific to one environment.
"""

import json
import os
import urllib.request

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, env

# TLS ends at CloudFront and again at the load balancer, which says in X-Forwarded-Proto what the browser used.
# CloudFront redirects plain HTTP, so Django does not; health checks inside the VPC are plain HTTP.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = False
SILENCED_SYSTEM_CHECKS = ["security.W008"]  # the redirect is CloudFront's, above
SECURE_HSTS_SECONDS = 63_072_000  # two years (CloudFront sends the same header for the static apps)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
CSRF_TRUSTED_ORIGINS = [o for o in env("NS_CSRF_TRUSTED_ORIGINS", "").split(",") if o]


def _task_ip() -> str:
    """The task's private address, so the load balancer's health checks (Host: <ip>) pass the host check."""
    uri = os.environ.get("ECS_CONTAINER_METADATA_URI_V4", "")
    if not uri.startswith("http://169.254.170.2/"):
        return ""
    try:
        with urllib.request.urlopen(uri, timeout=1) as response:  # noqa: S310 (the fixed ECS metadata address)
            networks = json.load(response).get("Networks") or [{}]
        return str((networks[0].get("IPv4Addresses") or [""])[0])
    except (OSError, ValueError):
        return ""


# "localhost" is for the image's own health check, which runs inside the container.
ALLOWED_HOSTS = [*ALLOWED_HOSTS, "localhost", *filter(None, [_task_ip()])]
