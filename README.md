# AuditPilot
### Multi-Agent AI Audit and Risk Copilot

AuditPilot is an AI-powered financial audit and risk analysis application combining deterministic audit checks, Google Gemini, and Google Agent Development Kit (ADK).

## Features
- Financial dataset validation and trial balance verification
- Duplicate and split payment detection
- Employee self-approval detection
- Ghost vendor identification
- Vendor-employee bank account overlap detection
- Weekend and round-payment screening
- Benford's Law analysis
- Prompt-injection detection
- Evidence-based risk classification
- Gemini-powered AI assistant
- Multi-agent audit coordination
- PDF, HTML, and JSON report generation
- CSV upload and validation
- Interactive audit dashboard

## Technology Stack
- Backend: Python, FastAPI, Pandas, Pydantic
- AI: Google Gemini API, Google ADK
- Frontend: React, Vite, JavaScript, CSS
- Testing: Pytest

## Application Modules
1. Overview Dashboard
2. Fraud Detection
3. Vendor Risks
4. Audit Execution
5. AI Assistant
6. Reports
7. Settings
8. Data Upload

## Installation

### Backend
Clone the repository, create a virtual environment, and install dependencies:

    git clone git@github.com:sharvarigajbhiye41-tech/auditpilot.git
    cd auditpilot
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

Configure your Gemini API key in `auditpilot/.env`. Never commit this file.

### Start Backend

    uvicorn auditpilot.api.app:app --host 127.0.0.1 --port 8000

### Start Frontend

    cd frontend
    npm install
    npm run dev

## Access the Application
- Frontend: http://localhost:5173
- API documentation: http://127.0.0.1:8000/docs
- Backend health: http://127.0.0.1:8000/api/health

## Run Tests

    pytest -q

## Audit Workflow
1. Upload and validate financial datasets.
2. Execute deterministic audit checks.
3. Coordinate AI agents for audit analysis.
4. Review findings and risk classifications.
5. Generate and download audit reports.

## Project
Developed as an AI-powered financial audit and risk analysis project.
