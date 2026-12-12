import asyncio
from contextlib import contextmanager
from typing import Any

from google.adk.apps import App
from google.adk.models import BaseLlm
from google.adk.runners import InMemoryRunner
from google.genai import types

from auditpilot.agent import root_agent
from auditpilot.agents import SPECIALIST_AGENTS
from auditpilot.config import (
    MissingCredentialsError,
    create_gemini_model,
    load_gemini_config,
)
from auditpilot.tools.risk_engine import build_risk_classification


@contextmanager
def _bind_agent_models(model: BaseLlm | str):
    """Temporarily bind a model across the coordinator and specialist agents."""
    agents = (root_agent, *SPECIALIST_AGENTS)
    previous = [agent.model for agent in agents]
    for agent in agents:
        agent.model = model
    try:
        yield
    finally:
        for agent, orig in zip(agents, previous):
            agent.model = orig


class AuditPilotAssistant:
    """Natural-language audit assistant backed by AuditPilot's ADK multi-agent pipeline."""

    def __init__(
        self,
        *,
        model: BaseLlm | str | None = None,
        app_name: str = "auditpilot",
        user_id: str = "auditor",
    ) -> None:
        self.model = model
        self.app_name = app_name
        self.user_id = user_id

    def _resolve_model(self) -> BaseLlm | str:
        if self.model is not None:
            return self.model
        config = load_gemini_config()
        return create_gemini_model(config, require_credentials=True)

    async def ask_async(self, question: str) -> dict[str, Any]:
        """Run a natural-language audit query grounded in deterministic audit evidence."""
        cleaned = (question or "").strip()
        if not cleaned:
            raise ValueError("Audit question must not be empty.")

        resolved_model = self._resolve_model()
        deterministic_evidence = build_risk_classification()

        with _bind_agent_models(resolved_model):
            app = App(name=self.app_name, root_agent=root_agent)
            runner = InMemoryRunner(app=app)
            try:
                session = await runner.session_service.create_session(
                    app_name=self.app_name,
                    user_id=self.user_id,
                )
                final_text = ""
                async for event in runner.run_async(
                    user_id=self.user_id,
                    session_id=session.id,
                    new_message=types.Content(
                        role="user",
                        parts=[types.Part.from_text(text=cleaned)],
                    ),
                ):
                    if event.is_final_response() and event.content and event.content.parts:
                        final_text = "".join(p.text or "" for p in event.content.parts)
            finally:
                await runner.close()

        model_label = (
            resolved_model.model
            if isinstance(resolved_model, BaseLlm)
            else str(resolved_model)
        )
        status = "PARTIAL" if "[PARTIAL_FAILURE]" in final_text else "OK"
        return {
            "question": cleaned,
            "answer": final_text,
            "model": model_label,
            "status": status,
            "deterministic_evidence": deterministic_evidence,
        }

    def ask(self, question: str) -> dict[str, Any]:
        """Synchronous wrapper around `ask_async`."""
        return asyncio.run(self.ask_async(question))


def ask_audit_assistant(
    question: str,
    *,
    model: BaseLlm | str | None = None,
) -> dict[str, Any]:
    """Ask a natural-language audit question, returning a safe structured error if unconfigured."""
    assistant = AuditPilotAssistant(model=model)
    try:
        return assistant.ask(question)
    except MissingCredentialsError as exc:
        return {
            "question": question,
            "answer": "",
            "model": None,
            "status": "ERROR",
            "error": str(exc),
            "deterministic_evidence": build_risk_classification(),
        }
