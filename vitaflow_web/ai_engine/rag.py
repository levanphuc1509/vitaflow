"""Backward-compatible shim: re-export rag from backend.ai_engine."""
from backend.ai_engine.rag import *  # noqa: F401,F403
from backend.ai_engine.rag import _read_food_csv  # noqa: F401
