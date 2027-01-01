"""Unified offline AI Agent package for SAMS."""

from app.agent.orchestrator import AttendanceAgent, agent
from app.agent.providers import (
    DeterministicFallbackProvider,
    LLMProvider,
    OllamaProvider,
    get_provider,
)

__all__ = [
    "AttendanceAgent",
    "DeterministicFallbackProvider",
    "LLMProvider",
    "OllamaProvider",
    "agent",
    "get_provider",
]
