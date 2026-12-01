"""
app/main.py

FastAPI application entry point.

Endpoints:
  GET    /                      — serve the chat UI
  POST   /chat                  — invoke the LangGraph agent for one turn
  DELETE /session/{session_id}  — clear MemorySaver state for a session
"""

from __future__ import annotations

import asyncio
import logging
from time import perf_counter
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.graph import graph

logger = logging.getLogger("uvicorn.error")

_BASE = Path(__file__).parent.parent  # project root

app = FastAPI(title="Olist Agentic Chatbot")


# ---------------------------------------------------------------------------
# Request schema
# ---------------------------------------------------------------------------

class ChatIn(BaseModel):
    session_id: str
    message: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/", response_class=FileResponse)
async def index():
    """Serve the chat UI."""
    return FileResponse(str(_BASE / "templates" / "index.html"))


@app.post("/chat")
async def chat(body: ChatIn):
    """Run one conversational turn through the LangGraph agent."""
    started = perf_counter()
    try:
        turn = graph.ainvoke(
            {"question": body.message},
            config={
                "configurable": {"thread_id": body.session_id},
                "recursion_limit": 25,
            },
        )
        out = await asyncio.wait_for(turn, timeout=30)
        return out["response"]
    except asyncio.TimeoutError:
        return {"type": "error", "message": "The request timed out. Please try again."}
    except Exception:
        logger.exception("Unhandled error in /chat for session %s", body.session_id)
        return {"type": "error", "message": "Something went wrong. Please try again."}
    finally:
        logger.info("Chat turn completed in %.2fs", perf_counter() - started)


@app.delete("/session/{session_id}")
async def delete_session(session_id: str):
    """Clear the MemorySaver checkpoint for the given session."""
    try:
        graph.checkpointer.delete_thread(session_id)
        return {"deleted": True, "session_id": session_id}
    except Exception:
        logger.exception("Failed to delete session %s", session_id)
        return {"deleted": False, "session_id": session_id}
