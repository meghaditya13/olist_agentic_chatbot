"""
app/graph.py

LangGraph StateGraph for the Olist agentic chatbot.

Nodes (in execution order):
  guard      – coarse regex block + per-turn state reset
  plan       – LLM call → Plan object
  validate   – sqlglot SQL validation + LIMIT injection
  execute    – DuckDB query execution (via asyncio.to_thread)
  chart      – Plotly chart rendering
  summarize  – LLM narrative summary (optional)
  finish     – build response dict, update history

Routing is entirely driven by the contents of State after each node.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional, TypedDict

from langgraph.graph import END, StateGraph
from langgraph.checkpoint.memory import MemorySaver

from app.catalog import TABLES, get_system_prompt
from app.config import DIALECT, MAX_CLARIFY, MAX_REPAIR, SAMPLE_ROWS
from app.llm import Plan, plan_call, summary_call
from app.safety import BLOCKED, validate_sql
from app.tools import make_chart, run_sql

logger = logging.getLogger(__name__)

_ALLOWED_TABLES: set[str] = set(TABLES.keys())


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class State(TypedDict, total=False):
    question:      str
    history:       list[dict]        # [{"user": ..., "assistant": ...}, ...]
    plan:          Optional[Plan]
    clarify_count: int
    repairs:       int
    sql_error:     Optional[str]
    columns:       list
    rows:          list
    row_count:     int
    chart_json:    Optional[dict]
    summary:       Optional[str]
    response:      Optional[dict]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _refused(message: str) -> dict:
    return {"type": "refused", "message": message}


def _clarify(message: str) -> dict:
    return {"type": "clarify", "message": message}


def _error(message: str) -> dict:
    return {"type": "error", "message": message}


# ---------------------------------------------------------------------------
# Node: guard
# ---------------------------------------------------------------------------

def guard(state: State) -> State:
    """Reset per-turn fields and apply coarse regex guardrail."""
    updates: State = {
        "plan":       None,
        "repairs":    0,
        "sql_error":  None,
        "columns":    [],
        "rows":       [],
        "row_count":  0,
        "chart_json": None,
        "summary":    None,
        "response":   None,
    }
    # Preserve cross-turn fields that may already be in state.
    if "history" not in state:
        updates["history"] = []
    if "clarify_count" not in state:
        updates["clarify_count"] = 0

    question = state.get("question", "")
    if BLOCKED.search(question):
        updates["response"] = _refused(
            "That request involves a write or destructive operation, which is not permitted."
        )

    return updates


# ---------------------------------------------------------------------------
# Node: plan
# ---------------------------------------------------------------------------

async def plan(state: State) -> State:
    """Call the LLM to produce a Plan from the current question + history."""
    question      = state.get("question", "")
    history       = state.get("history", [])
    sql_error     = state.get("sql_error")
    current_plan  = state.get("plan")
    clarify_count = state.get("clarify_count", 0)

    # Build the user-facing contents string.
    recent = history[-6:]
    history_text = ""
    for turn in recent:
        history_text += f"User: {turn['user']}\nAssistant: {turn['assistant']}\n"

    contents = history_text + f"User: {question}"

    # On a repair pass, append the previous SQL and the error so the LLM can fix it.
    if sql_error:
        contents += (
            f"\n\n[Repair pass]\nPrevious SQL:\n{current_plan.sql if current_plan and current_plan.sql else '(none)'}"
            f"\nError: {sql_error}"
        )

    try:
        new_plan = await plan_call(get_system_prompt(), contents)
    except Exception:
        logger.exception("plan_call failed")
        return {"response": _error("Something went wrong. Please try again.")}

    if new_plan.status == "refuse":
        reason = new_plan.refusal_reason or "That request is not permitted."
        return {"plan": new_plan, "response": _refused(reason)}

    if new_plan.status == "clarify":
        new_count = clarify_count + 1
        if new_count > MAX_CLARIFY:
            return {
                "plan":          new_plan,
                "clarify_count": new_count,
                "response":      _error(
                    "I've asked for clarification too many times. "
                    "Please rephrase your question with more details."
                ),
            }
        question_text = new_plan.clarifying_question or "Could you provide more details?"
        return {
            "plan":          new_plan,
            "clarify_count": new_count,
            "response":      _clarify(question_text),
        }

    # status == "sql"
    return {"plan": new_plan, "sql_error": None}


# ---------------------------------------------------------------------------
# Node: validate
# ---------------------------------------------------------------------------

def _repair(state: State, error: str) -> State:
    repairs = state.get("repairs", 0)
    if repairs >= MAX_REPAIR:
        return {"response": _error("I couldn't run a valid query. Please rephrase your question.")}
    return {"repairs": repairs + 1, "sql_error": error}


def validate(state: State) -> State:
    """Run sqlglot validation on the LLM-generated SQL."""
    current_plan = state.get("plan")
    if current_plan and current_plan.sql:
        sql, err = validate_sql(current_plan.sql, _ALLOWED_TABLES, DIALECT)
    else:
        sql, err = None, "No SQL was produced by the planner."
    if err:
        return _repair(state, err)

    # Mutate the plan's sql field with the normalised (possibly LIMIT-injected) SQL.
    updated_plan = current_plan.model_copy(update={"sql": sql})
    return {"plan": updated_plan, "sql_error": None}


# ---------------------------------------------------------------------------
# Node: execute
# ---------------------------------------------------------------------------

async def execute(state: State) -> State:
    """Run the validated SQL against DuckDB via asyncio.to_thread."""
    current_plan = state.get("plan")
    sql = current_plan.sql if current_plan else None
    if not sql:
        return _repair(state, "No SQL available to execute.")

    try:
        result = await asyncio.to_thread(run_sql, sql)
    except TimeoutError:
        return {"response": _error("The query timed out. Try a narrower question.")}
    except Exception as exc:
        logger.warning("DuckDB query failed: %s", exc)
        return _repair(state, str(exc))

    columns   = result["columns"]
    rows      = result["rows"]
    row_count = result["row_count"]

    if row_count == 0 and not state.get("repairs"):
        return _repair(state, "Query returned zero rows.")

    return {
        "columns":   columns,
        "rows":      rows,
        "row_count": row_count,
        "sql_error": None,
    }


# ---------------------------------------------------------------------------
# Node: chart
# ---------------------------------------------------------------------------

def chart(state: State) -> State:
    """Render a Plotly chart from the SQL results, if a ChartSpec was planned."""
    current_plan = state.get("plan")
    chart_spec   = current_plan.chart if current_plan else None

    chart_json = make_chart(state.get("rows", []), state.get("columns", []), chart_spec)
    return {"chart_json": chart_json}


# ---------------------------------------------------------------------------
# Node: summarize
# ---------------------------------------------------------------------------

async def summarize(state: State) -> State:
    """Ask the LLM for a narrative summary of the query results."""
    question  = state.get("question", "")
    columns   = state.get("columns", [])
    rows      = state.get("rows", [])
    row_count = state.get("row_count", 0)

    try:
        text = await asyncio.wait_for(
            summary_call(question, columns, rows[:SAMPLE_ROWS], row_count), timeout=6
        )
        return {"summary": text}
    except Exception:
        logger.exception("summary_call failed — continuing without summary")
        return {"summary": None}


# ---------------------------------------------------------------------------
# Node: finish
# ---------------------------------------------------------------------------

def finish(state: State) -> State:
    """Build the final response dict and update session history."""
    # If a response has already been set (refused / clarify / error), use it.
    response = state.get("response")
    if response is None:
        # Build an answer response from whatever is in state.
        columns   = state.get("columns", [])
        rows      = state.get("rows", [])
        row_count = state.get("row_count", 0)
        current_plan = state.get("plan")

        if row_count == 0 and not state.get("sql_error"):
            response = {
                "type":    "answer",
                "message": "No matching data found.",
                "sql":     current_plan.sql if current_plan else None,
                "columns": columns,
                "rows":    [],
                "data":    None,
                "chart":   None,
                "summary": None,
            }
        else:
            # Build the data sub-object the frontend expects
            preview = rows[:20]
            data_obj = {
                "columns":    columns,
                "preview":    [list(r) for r in preview],
                "total_rows": row_count,
            } if rows else None

            response = {
                "type":    "answer",
                "message": state.get("summary") or f"Query returned {row_count} row(s).",
                "sql":     current_plan.sql if current_plan else None,
                "columns": columns,
                "rows":    rows,
                "data":    data_obj,
                "chart":   state.get("chart_json"),
                "summary": state.get("summary"),
            }

    # Append this turn to history.
    question = state.get("question", "")
    history  = list(state.get("history", []))
    history.append({
        "user":      question,
        "assistant": response.get("message") or response.get("type", ""),
    })
    # Cap history at 6 turns.
    history = history[-6:]

    return {"response": response, "history": history}


# ---------------------------------------------------------------------------
# Routing functions
# ---------------------------------------------------------------------------

def route_guard(state: State) -> str:
    return "finish" if state.get("response") else "plan"


def route_plan(state: State) -> str:
    return "finish" if state.get("response") else "validate"


def route_validate(state: State) -> str:
    if state.get("response"):
        return "finish"
    if state.get("sql_error"):
        return "plan"
    return "execute"


def route_execute(state: State) -> str | list[str]:
    if state.get("response"):
        return "finish"
    if state.get("sql_error"):
        return "plan"
    if not state.get("row_count"):
        return "finish"
    current_plan = state.get("plan")
    optional_nodes = []
    if current_plan and current_plan.chart:
        optional_nodes.append("chart")
    if current_plan and current_plan.needs_summary:
        optional_nodes.append("summarize")
    if optional_nodes:
        return optional_nodes
    return "finish"


# ---------------------------------------------------------------------------
# Graph compilation
# ---------------------------------------------------------------------------

def _build_graph() -> StateGraph:
    builder = StateGraph(State)

    builder.add_node("guard",    guard)
    builder.add_node("plan",     plan)
    builder.add_node("validate", validate)
    builder.add_node("execute",  execute)
    builder.add_node("chart",    chart)
    builder.add_node("summarize", summarize)
    builder.add_node("finish",   finish)

    builder.set_entry_point("guard")

    builder.add_conditional_edges("guard",    route_guard,    {"finish": "finish", "plan": "plan"})
    builder.add_conditional_edges("plan",     route_plan,     {"finish": "finish", "validate": "validate"})
    builder.add_conditional_edges(
        "validate", route_validate,
        {"finish": "finish", "plan": "plan", "execute": "execute"},
    )
    builder.add_conditional_edges(
        "execute", route_execute,
        {"finish": "finish", "plan": "plan", "chart": "chart", "summarize": "summarize"},
    )
    builder.add_edge("chart", "finish")

    builder.add_edge("summarize", "finish")
    builder.add_edge("finish",    END)

    return builder


graph = _build_graph().compile(checkpointer=MemorySaver())
