"""Backward-compatible shim: re-export AI engine modules from backend.ai_engine."""
from backend.ai_engine import *  # noqa: F401,F403
from backend.ai_engine import body_metrics, calculator, dietary, llm, rag  # noqa: F401
