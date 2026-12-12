from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from auditpilot.api.service import (
    answer_audit_question,
    get_dashboard_data,
    get_fraud_findings_data,
    get_settings_data,
    get_vendor_risks_data,
    list_generated_reports,
    record_activity,
    resolve_report_download_path,
    run_full_audit_pipeline,
    validate_and_save_csv_upload,
)
from auditpilot.reporting import generate_and_save_reports


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


class AuditRunRequest(BaseModel):
    invoke_agents: bool = True
    generate_reports: bool = False


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    include_ai: bool = True


class ReportGenerateRequest(BaseModel):
    include_ai_analysis: bool = True


app = FastAPI(
    title="AuditPilot API",
    description="Backend API for the AuditPilot Multi-Agent Financial Audit & Risk Copilot",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "auditpilot"}


@app.get("/api/dashboard")
def api_dashboard() -> dict[str, Any]:
    return get_dashboard_data()


@app.post("/api/upload")
async def api_upload_csv(
    file: UploadFile = File(...),
    dataset_name: str | None = Form(None),
    confirm_overwrite: bool = Form(False),
) -> dict[str, Any]:
    filename = dataset_name or file.filename or ""
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are accepted.")

    raw_bytes = await file.read()
    try:
        return validate_and_save_csv_upload(
            filename,
            raw_bytes,
            confirm_overwrite=confirm_overwrite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/audit/run")
def api_run_audit(payload: AuditRunRequest | None = None) -> dict[str, Any]:
    req = payload or AuditRunRequest()
    return run_full_audit_pipeline(
        invoke_agents=req.invoke_agents,
        generate_reports=req.generate_reports,
    )


@app.get("/api/audit/findings")
def api_audit_findings(
    category: str | None = Query(None),
    severity: str | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
) -> dict[str, Any]:
    return get_fraud_findings_data(
        category=category,
        severity=severity,
        search=search,
        limit=limit,
    )


@app.get("/api/vendors/risks")
def api_vendor_risks() -> dict[str, Any]:
    return get_vendor_risks_data()


@app.post("/api/assistant/chat")
def api_assistant_chat(payload: ChatRequest) -> dict[str, Any]:
    try:
        return answer_audit_question(
            payload.question,
            include_ai=payload.include_ai,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/reports")
def api_list_reports() -> dict[str, Any]:
    return {"reports": list_generated_reports()}


@app.post("/api/reports/generate")
def api_generate_reports(payload: ReportGenerateRequest | None = None) -> dict[str, Any]:
    req = payload or ReportGenerateRequest()
    res = generate_and_save_reports(include_ai_analysis=req.include_ai_analysis)
    report_id = next(iter(res["files"].values())).stem
    record_activity("Reports Generated", f"Created PDF, HTML, JSON bundle {report_id}", "OK")
    return {
        "report_id": report_id,
        "executive_summary": res["report"]["executive_summary"],
        "ai_status": res["report"]["ai_analysis"]["status"],
        "files": {
            fmt: f"/api/reports/{report_id}/download?format={fmt}"
            for fmt in res["files"]
        },
    }


@app.get("/api/reports/{report_id}/download")
def api_download_report(
    report_id: str,
    format: str = Query("pdf"),
) -> FileResponse:
    try:
        path = resolve_report_download_path(report_id, format)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    media_types = {
        "pdf": "application/pdf",
        "html": "text/html; charset=utf-8",
        "json": "application/json",
    }
    return FileResponse(
        path=path,
        media_type=media_types[format.lower()],
        filename=path.name,
    )


@app.get("/api/settings")
def api_settings() -> dict[str, Any]:
    return get_settings_data()


if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
