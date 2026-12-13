"""Host settings, read by a fresh interpreter with a given environment."""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PRINT_HOSTS = (
    "import json, django; from django.conf import settings; django.setup(); "
    "print(json.dumps(settings.ALLOWED_HOSTS))"
)


def allowed_hosts(**env: str) -> list[str]:
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "RENDER"))}
    result = subprocess.run(
        [sys.executable, "-c", PRINT_HOSTS],
        cwd=BACKEND,
        env={
            **clean,
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "DJANGO_SECRET_KEY": "test-only",
            "DJANGO_ALLOWED_HOSTS": "example.com",
            **env,
        },
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_render_host_name_is_allowed() -> None:
    hosts = allowed_hosts(RENDER_EXTERNAL_HOSTNAME="spotter.onrender.com")
    assert hosts == ["example.com", "spotter.onrender.com"]


def test_only_configured_hosts_elsewhere() -> None:
    assert allowed_hosts() == ["example.com"]
