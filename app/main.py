"""Entrypoint for the Regulatory Readiness Dashboard web UI.

Typical usage (run by an IT / DevOps team, then the URL is shared with
the non-technical regulatory users)::

    python -m app.main
    # Server starts on http://0.0.0.0:8000

Environment variables:

- ``READINESS_RUNS_DIR`` (default: ``./runs``) — directory where signed
  run snapshots are written. Should be on a persistent volume.
- ``READINESS_HOST`` (default: ``0.0.0.0``)
- ``READINESS_PORT`` (default: ``8000``)
- ``OPENAI_API_KEY`` (optional) — only required if the operator wants to
  enable the optional LLM advisory review checkbox in the UI. Without
  it, the core deterministic pipeline runs normally.

A ``.env`` file placed next to ``pyproject.toml`` is auto-loaded at
startup if present (see ``.env.example``). The ASGI application object
itself lives at ``app.src.services.regulatory.web:app`` so production
deployments can be driven by gunicorn/uvicorn directly without invoking
this launcher.
"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn

from app.src.services.regulatory.web import create_app


def _load_dotenv_if_present() -> None:
    """Load a ``.env`` file if ``python-dotenv`` is installed.

    We walk up from this file to find the first ``.env`` in an ancestor
    directory. Missing file or missing library is a silent no-op — the
    app works fine with the plain process environment too.
    """

    try:
        from dotenv import load_dotenv
    except ImportError:
        return

    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        env_path = candidate / ".env"
        if env_path.is_file():
            load_dotenv(env_path, override=False)
            return


def main() -> None:
    _load_dotenv_if_present()

    runs_dir = Path(os.getenv("READINESS_RUNS_DIR", "runs"))
    host = os.getenv("READINESS_HOST", "0.0.0.0")
    port = int(os.getenv("READINESS_PORT", "8000"))

    app = create_app(runs_dir=runs_dir)

    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
