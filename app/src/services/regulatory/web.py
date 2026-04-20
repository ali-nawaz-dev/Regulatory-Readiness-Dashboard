"""FastAPI browser UI for the regulatory readiness toolchain.

Designed for non-technical end users: the landing page asks for four
JSON files (one per upstream tool), an optional policy file, and a run
identifier. Submitting the form runs the full deterministic pipeline,
writes a signed immutable snapshot, and renders the existing HTML
dashboard with download links.

This module exposes only the FastAPI ``app``. Launching is handled by
``app/main.py``.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.src.services.regulatory.advisory import review_endpoint_rationale
from app.src.services.regulatory.assembler import assemble_evidence_bundle
from app.src.services.regulatory.consistency import check_contradictions
from app.src.services.regulatory.dashboard import render_dashboard
from app.src.services.regulatory.deficiency import generate_deficiency_report
from app.src.services.regulatory.errors import MissingProvenanceError
from app.src.services.regulatory.policy import Policy
from app.src.services.regulatory.postmarket import draft_postmarket_plan
from app.src.services.regulatory.report import build_readiness_report
from app.src.services.regulatory.scoring import score_readiness
from app.src.services.regulatory.snapshot import sign_and_snapshot

DEFAULT_RUNS_DIR = Path("runs")

UPSTREAM_SLOTS = (
    ("discovery", "Discovery artifact"),
    ("retrospective", "Retrospective observational artifact"),
    ("simulation", "Simulation / in-silico artifact"),
    ("trial_design", "Trial-design artifact"),
)

_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def create_app(runs_dir: Path | str | None = None) -> FastAPI:
    """Factory for the FastAPI application.

    Parameters
    ----------
    runs_dir:
        Directory under which each run's signed snapshot is written.
        Defaults to ``./runs`` relative to the process working directory.
    """

    resolved_runs_dir = Path(runs_dir) if runs_dir else DEFAULT_RUNS_DIR
    resolved_runs_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="Regulatory Readiness Dashboard",
        description=(
            "Upload upstream evidence artifacts and generate a signed "
            "readiness dossier with deficiencies, post-market plan, and "
            "audit-ready snapshot."
        ),
        version="1.0.0",
    )
    app.state.runs_dir = resolved_runs_dir

    _register_routes(app)
    return app


# ---------------------------------------------------------------------------
# Templates (inline; intentionally no Jinja to keep deps light)
# ---------------------------------------------------------------------------


def _page(title: str, body: str, *, banner: str = "") -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{escape(title)}</title>
<style>
:root {{ color-scheme: light; }}
body {{
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  margin: 0; padding: 32px; background: #f7f8fa; color: #1b2430;
}}
h1 {{ margin: 0 0 8px 0; font-size: 22px; }}
p.lead {{ color: #5a6473; margin: 0 0 20px 0; }}
.card {{
  background: white; border: 1px solid #d7dbe0; border-radius: 10px;
  padding: 24px; margin-bottom: 16px; max-width: 760px;
}}
label {{ display: block; font-size: 13px; font-weight: 600; margin: 14px 0 4px 0; }}
input[type=text], input[type=file] {{
  width: 100%; padding: 8px 10px; border: 1px solid #d7dbe0;
  border-radius: 6px; font-size: 14px; background: white;
}}
button {{
  background: #2a5fb0; color: white; padding: 10px 20px; border: 0;
  border-radius: 6px; font-size: 14px; font-weight: 600; cursor: pointer;
  margin-top: 16px;
}}
button:hover {{ background: #1e4a8f; }}
.hint {{ color: #5a6473; font-size: 12px; margin-top: 4px; }}
.banner {{
  background: #fbe0e0; border-left: 4px solid #b22222; color: #5b1212;
  padding: 12px 16px; border-radius: 6px; margin-bottom: 16px;
  max-width: 760px;
}}
.links a {{ color: #2a5fb0; text-decoration: none; font-weight: 500; }}
.links a:hover {{ text-decoration: underline; }}
.downloads {{
  display: flex; flex-wrap: wrap; gap: 12px; margin: 12px 0 20px 0;
}}
.downloads a {{
  display: inline-block; padding: 8px 14px; background: white;
  border: 1px solid #d7dbe0; border-radius: 6px; font-size: 13px;
  font-weight: 500; color: #1b2430; text-decoration: none;
}}
.downloads a:hover {{ border-color: #2a5fb0; color: #2a5fb0; }}
</style>
</head>
<body>
{banner}
{body}
</body>
</html>
"""


def _render_upload_form(error_message: str = "") -> str:
    slot_inputs = "\n".join(
        f"""
      <label for="{slot}">{escape(label)} <span style="color:#b22222">*</span></label>
      <input type="file" id="{slot}" name="{slot}" accept=".json,application/json" required />
        """
        for slot, label in UPSTREAM_SLOTS
    )
    banner = (
        f'<div class="banner"><strong>Could not generate the report:</strong> '
        f"{escape(error_message)}</div>"
        if error_message
        else ""
    )
    body = f"""
<div class="card">
  <h1>Regulatory Readiness Dashboard</h1>
  <p class="lead">Upload the four upstream evidence artifacts. The system
    validates provenance, detects contradictions, scores readiness, drafts a
    post-market plan, and produces a signed, immutable run snapshot you can
    share with regulatory reviewers.</p>
  <form action="/analyze" method="post" enctype="multipart/form-data">
    <label for="run_id">Run identifier</label>
    <input type="text" id="run_id" name="run_id" placeholder="e.g. prog-alpha-2026-q1" />
    <div class="hint">Optional. Letters, digits, underscores and hyphens only. Auto-generated if left blank.</div>

    {slot_inputs}

    <label for="policy">Policy file (optional)</label>
    <input type="file" id="policy" name="policy" accept=".json,application/json" />
    <div class="hint">If omitted, the built-in default policy is used.</div>

    <label style="margin-top:12px; display:flex; align-items:flex-start; gap:10px; font-weight:normal;">
      <input type="checkbox" id="enable_advisory" name="enable_advisory" value="1" style="margin-top:4px;" />
      <span>
        <strong>Enable LLM advisory review (optional).</strong>
        <div class="hint" style="margin-top:2px;">Adds an informational LLM-generated assessment of endpoint rationale strength. Runs only when the server has <code>OPENAI_API_KEY</code> set. Does <em>not</em> affect scoring, gating, or the canonical report &mdash; stored as a separate artifact and shown in its own section.</div>
      </span>
    </label>

    <button type="submit">Run readiness check</button>
  </form>
</div>
"""
    return _page("Regulatory Readiness Dashboard", body, banner=banner)


def _render_results_page(
    run_id: str,
    dashboard_html: str,
    score: float,
    blocking: int,
    *,
    has_advisory: bool = False,
) -> str:
    """Inject a slim download strip into the dashboard HTML.

    ``dashboard_html`` is a full ``<!doctype html>`` document produced by
    :func:`render_dashboard`. We keep its own wide layout and styles and
    prepend a sticky top bar with download links, so the dashboard
    renders full-width the same way it does when archived on disk.
    """

    strip = f"""
<div class="runbar">
  <div class="runbar-inner">
    <div class="runbar-meta">
      <strong>Run {escape(run_id)}</strong>
      <span>readiness {score * 100:.1f}% &middot; {blocking} blocking</span>
    </div>
    <div class="runbar-actions">
      <a href="/runs/{escape(run_id)}/report.json" download>report.json</a>
      <a href="/runs/{escape(run_id)}/dashboard.html" download>dashboard.html</a>
      <a href="/runs/{escape(run_id)}/manifest.json" download>MANIFEST.json</a>
      {(f'<a href="/runs/{escape(run_id)}/advisory.json" download>advisory.json</a>') if has_advisory else ''}
      <a href="/" class="runbar-primary">New run</a>
    </div>
  </div>
</div>
"""
    # Overrides relative to the standalone dashboard:
    #   - Body padding is collapsed; content cards are capped at 1280px and
    #     centered so they don't spread edge-to-edge on wide monitors (the
    #     reason the standalone HTML looked "half empty" when served here).
    #   - A sticky dark top bar is prepended for downloads + navigation.
    #     The bar itself is edge-to-edge; its contents are capped to the
    #     same 1280px column so everything aligns.
    strip_css = """
<style>
body { padding: 20px 24px 24px; }
body > .card,
body > .grid,
body > .banner,
body > .footer {
  max-width: 1280px;
  margin-left: auto;
  margin-right: auto;
}
.runbar {
  position: sticky; top: 0; z-index: 10;
  background: #0f172a; color: #e2e8f0;
  border-bottom: 1px solid #1e293b;
  margin: -20px -24px 20px -24px;
  padding: 10px 24px;
  font-size: 13px;
}
.runbar-inner {
  max-width: 1280px;
  margin: 0 auto;
  display: flex; align-items: center; gap: 20px;
  flex-wrap: wrap; justify-content: space-between;
}
.runbar-meta { display: flex; gap: 12px; align-items: baseline; }
.runbar-meta span { color: #94a3b8; font-size: 12px; }
.runbar-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.runbar-actions a {
  color: #e2e8f0; text-decoration: none; padding: 5px 10px;
  border: 1px solid #334155; border-radius: 5px; font-size: 12px;
}
.runbar-actions a:hover { background: #1e293b; }
.runbar-actions a.runbar-primary {
  background: #2a5fb0; border-color: #2a5fb0; color: white;
}
.runbar-actions a.runbar-primary:hover { background: #1e4a8f; }
</style>
"""

    if "</head>" in dashboard_html:
        dashboard_html = dashboard_html.replace("</head>", strip_css + "</head>", 1)
    if "<body>" in dashboard_html:
        dashboard_html = dashboard_html.replace("<body>", "<body>" + strip, 1)
    return dashboard_html


# ---------------------------------------------------------------------------
# Route registration
# ---------------------------------------------------------------------------


def _register_routes(app: FastAPI) -> None:
    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return HTMLResponse(_render_upload_form())

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/analyze", response_class=HTMLResponse)
    async def analyze(
        request: Request,
        discovery: UploadFile = File(...),
        retrospective: UploadFile = File(...),
        simulation: UploadFile = File(...),
        trial_design: UploadFile = File(...),
        run_id: str = Form(""),
        policy: UploadFile | None = File(None),
        enable_advisory: str = Form(""),
    ) -> HTMLResponse:
        resolved_run_id = _resolve_run_id(run_id, request.app.state.runs_dir)

        try:
            artifacts = await _read_artifacts(
                [
                    ("discovery", discovery),
                    ("retrospective", retrospective),
                    ("simulation", simulation),
                    ("trial_design", trial_design),
                ]
            )
            policy_obj = (
                await _read_policy(policy) if _is_policy_provided(policy) else None
            )
        except HTTPException as exc:
            return HTMLResponse(
                _render_upload_form(error_message=exc.detail), status_code=400
            )

        try:
            bundle = assemble_evidence_bundle(artifacts)
        except MissingProvenanceError as exc:
            return HTMLResponse(
                _render_upload_form(error_message=str(exc)), status_code=400
            )

        contradictions = check_contradictions(bundle)
        score = score_readiness(bundle, contradictions, policy=policy_obj)
        deficiencies = generate_deficiency_report(bundle, contradictions, score)
        postmarket = draft_postmarket_plan(bundle, score)
        report = build_readiness_report(
            bundle, contradictions, score, deficiencies, postmarket
        )

        advisory_obj = None
        if _advisory_requested(enable_advisory):
            if not os.getenv("OPENAI_API_KEY"):
                return HTMLResponse(
                    _render_upload_form(
                        error_message=(
                            "LLM advisory requested but OPENAI_API_KEY is not "
                            "configured on the server. Uncheck the advisory box "
                            "to continue without it."
                        )
                    ),
                    status_code=400,
                )
            advisory_obj = review_endpoint_rationale(bundle)

        source_artifacts = {a["block_id"]: a for a in artifacts}
        sign_and_snapshot(
            report,
            run_id=resolved_run_id,
            out_dir=request.app.state.runs_dir,
            source_artifacts=source_artifacts,
            advisory=advisory_obj,
        )

        dashboard_html = render_dashboard(
            report,
            title=f"Readiness Dashboard · {resolved_run_id}",
            advisory=advisory_obj,
        )
        return HTMLResponse(
            _render_results_page(
                run_id=resolved_run_id,
                dashboard_html=dashboard_html,
                score=score.overall_readiness_score,
                blocking=len(score.blocking_issues),
                has_advisory=advisory_obj is not None,
            )
        )

    @app.get("/runs/{run_id}/dashboard.html", response_class=HTMLResponse)
    async def get_dashboard(request: Request, run_id: str) -> FileResponse:
        path = _snapshot_file(request, run_id, "readiness_report.html")
        return FileResponse(path, media_type="text/html")

    @app.get("/runs/{run_id}/report.json")
    async def get_report(request: Request, run_id: str) -> FileResponse:
        path = _snapshot_file(request, run_id, "readiness_report.json")
        return FileResponse(path, media_type="application/json")

    @app.get("/runs/{run_id}/manifest.json")
    async def get_manifest(request: Request, run_id: str) -> FileResponse:
        path = _snapshot_file(request, run_id, "MANIFEST.json")
        return FileResponse(path, media_type="application/json")

    @app.get("/runs/{run_id}/advisory.json")
    async def get_advisory(request: Request, run_id: str) -> FileResponse:
        path = _snapshot_file(request, run_id, "advisory_review.json")
        return FileResponse(path, media_type="application/json")

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    async def run_landing(request: Request, run_id: str) -> RedirectResponse:
        _snapshot_file(request, run_id, "readiness_report.html")
        return RedirectResponse(url=f"/runs/{run_id}/dashboard.html")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _resolve_run_id(user_run_id: str, runs_dir: Path) -> str:
    if user_run_id:
        if not _RUN_ID_PATTERN.match(user_run_id):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Run identifier must match "
                    f"{_RUN_ID_PATTERN.pattern} (letters, digits, "
                    "underscores, hyphens; up to 64 chars)."
                ),
            )
        if (runs_dir / user_run_id).exists():
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Run '{user_run_id}' already exists. Snapshots are "
                    "write-once; choose a different identifier."
                ),
            )
        return user_run_id
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{timestamp}-{uuid.uuid4().hex[:6]}"


async def _read_artifacts(
    slots: list[tuple[str, UploadFile]],
) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for slot_name, upload in slots:
        raw = (await upload.read()).decode("utf-8")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Uploaded file for '{slot_name}' is not valid JSON: "
                    f"{exc.msg} (line {exc.lineno}, col {exc.colno})."
                ),
            ) from exc
        if not isinstance(parsed, dict):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Uploaded file for '{slot_name}' must be a JSON object "
                    "matching the EvidenceBlock schema."
                ),
            )
        artifacts.append(parsed)
    return artifacts


def _advisory_requested(value: str) -> bool:
    """Interpret the advisory checkbox value leniently.

    Browsers only submit the checkbox field when it is checked, and the
    value depends on the HTML attribute (we use ``value="1"``). Any
    non-empty truthy-looking string is accepted so the endpoint is also
    friendly to scripted callers.
    """

    return value.strip().lower() in {"1", "true", "on", "yes"}


def _is_policy_provided(upload: UploadFile | None) -> bool:
    """Return True only when the user actually selected a policy file.

    Browsers submit an empty multipart part for optional ``<input
    type=file>`` fields that were left blank. FastAPI materialises that
    as a truthy :class:`UploadFile` with no filename, so a plain
    ``if upload:`` check is not sufficient to decide whether the user
    actually provided a policy.
    """

    if upload is None:
        return False
    filename = (upload.filename or "").strip()
    return bool(filename)


async def _read_policy(upload: UploadFile) -> Policy:
    raw = (await upload.read()).decode("utf-8")
    if not raw.strip():
        raise HTTPException(
            status_code=400, detail="Policy upload was empty."
        )
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Policy file is not valid JSON: {exc.msg}.",
        ) from exc
    try:
        return Policy.model_validate(payload)
    except Exception as exc:  # pragma: no cover - pydantic raises many subclasses
        raise HTTPException(
            status_code=400, detail=f"Policy file is malformed: {exc}"
        ) from exc


def _snapshot_file(request: Request, run_id: str, filename: str) -> Path:
    runs_dir: Path = request.app.state.runs_dir
    snapshot_dir = runs_dir / run_id
    resolved = (snapshot_dir / filename).resolve()
    if not str(resolved).startswith(str(runs_dir.resolve())):
        raise HTTPException(status_code=400, detail="Invalid snapshot path.")
    if not resolved.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Snapshot file {filename!r} for run '{run_id}' not found.",
        )
    return resolved


app = create_app()
