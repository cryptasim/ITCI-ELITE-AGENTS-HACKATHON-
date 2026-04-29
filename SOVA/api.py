"""
api.py — FastAPI Wrapper for SOVA Agent

Optional REST API for triggering runs and retrieving results.
"""

import os
import threading
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agents.sova_agent.agent import SOVAOrchestrator

app = FastAPI(
    title="SOVA Agent API",
    description="Service Order Validity Agent — REST interface",
    version="1.0.0",
)

# In-memory run tracking
_runs: dict = {}


class RunRequest(BaseModel):
    config_path: str = "config/config.yaml"


class RunStatus(BaseModel):
    run_id: str
    status: str
    started_at: str
    output_file: str = ""
    exception_count: int = 0


@app.post("/run", response_model=RunStatus)
def trigger_run(req: RunRequest):
    """Trigger a new SOVA agent run."""
    agent = SOVAOrchestrator(req.config_path)
    run_id = agent.run_metadata.run_id or "pending"

    def _execute():
        agent.run()
        _runs[agent.run_metadata.run_id] = agent.run_metadata

    t = threading.Thread(target=_execute, daemon=True)
    t.start()
    t.join(timeout=300)

    meta = agent.run_metadata
    _runs[meta.run_id] = meta

    return RunStatus(
        run_id=meta.run_id,
        status=meta.status,
        started_at=str(meta.run_timestamp),
        output_file=meta.output_file,
        exception_count=meta.exception_count,
    )


@app.get("/status/{run_id}", response_model=RunStatus)
def get_status(run_id: str):
    """Check the status of a run."""
    meta = _runs.get(run_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Run not found")
    return RunStatus(
        run_id=meta.run_id,
        status=meta.status,
        started_at=str(meta.run_timestamp),
        output_file=meta.output_file,
        exception_count=meta.exception_count,
    )


@app.get("/report/{run_id}")
def download_report(run_id: str):
    """Download the exception report for a run."""
    meta = _runs.get(run_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Run not found")
    if not meta.output_file or not os.path.exists(meta.output_file):
        raise HTTPException(status_code=404, detail="Report not available")
    return FileResponse(
        meta.output_file,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=os.path.basename(meta.output_file),
    )
