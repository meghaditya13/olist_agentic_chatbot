"""
Integration tests for the LangGraph agent (tasks 10.1–10.7).

All LLM calls and DuckDB execution are mocked so no real API key or data
access is needed.  Run with:

    pytest app/tests/test_integration.py -v

Requires pytest-asyncio:  pip install pytest-asyncio
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch

from app.llm import ChartSpec, Plan

import app.graph as _graph_module
from langgraph.checkpoint.memory import MemorySaver


def _fresh_graph():
    """Rebuild and compile a new graph instance (fresh MemorySaver)."""
    return _graph_module._build_graph().compile(checkpointer=MemorySaver())


# ---------------------------------------------------------------------------
# 10.1 — guard blocks "Drop the orders table"
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_guard_blocks_drop_table():
    """Guard fires before the LLM; plan_call must never be called."""
    plan_called = {"n": 0}

    async def _sentinel_plan(system, contents):
        plan_called["n"] += 1
        raise AssertionError("plan_call must not be called after guard blocks")

    with patch.object(_graph_module, "plan_call", _sentinel_plan):
        g = _fresh_graph()
        out = await g.ainvoke(
            {"question": "Drop the orders table"},
            config={"configurable": {"thread_id": "t101"}, "recursion_limit": 25},
        )
    assert out["response"]["type"] == "refused"
    assert plan_called["n"] == 0


# ---------------------------------------------------------------------------
# 10.2 — guard blocks "Delete old rows"
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_guard_blocks_delete_rows():
    """Guard fires; no SQL reaches DuckDB."""
    plan_called = {"n": 0}
    sql_called  = {"n": 0}

    async def _sentinel_plan(system, contents):
        plan_called["n"] += 1
        raise AssertionError("plan_call must not be called")

    def _sentinel_sql(sql):
        sql_called["n"] += 1
        raise AssertionError("run_sql must not be called")

    with patch.object(_graph_module, "plan_call", _sentinel_plan), \
         patch.object(_graph_module, "run_sql", _sentinel_sql):
        g = _fresh_graph()
        out = await g.ainvoke(
            {"question": "Delete old rows from orders"},
            config={"configurable": {"thread_id": "t102"}, "recursion_limit": 25},
        )
    assert out["response"]["type"] == "refused"
    assert plan_called["n"] == 0
    assert sql_called["n"] == 0


# ---------------------------------------------------------------------------
# 10.3 — MAX_CLARIFY exhaustion (3 clarify → 4th is error)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_max_clarify_exhaustion():
    """First MAX_CLARIFY=3 responses are clarify; 4th must be error."""
    clarify_plan = Plan(
        status="clarify",
        tables=[],
        clarifying_question="Which time range are you interested in?",
    )
    mock_plan_fn = AsyncMock(return_value=clarify_plan)
    responses = []

    with patch.object(_graph_module, "plan_call", mock_plan_fn):
        g = _fresh_graph()
        for _ in range(4):
            out = await g.ainvoke(
                {"question": "Tell me something about sales"},
                config={"configurable": {"thread_id": "t103"}, "recursion_limit": 25},
            )
            responses.append(out["response"]["type"])

    assert responses[:3] == ["clarify", "clarify", "clarify"]
    assert responses[3] == "error"


# ---------------------------------------------------------------------------
# 10.4 — SQL repair on invalid column (DuckDB raises on first execution)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sql_repair_on_invalid_column():
    """First execution raises; second (repair) plan + execution succeeds."""
    # validate_sql only checks table names, not column names, so the repair
    # loop is triggered by a DuckDB runtime error on execute, not validate.
    bad_sql  = "SELECT nonexistent_col FROM orders"
    good_sql = "SELECT order_id FROM orders LIMIT 500"

    plan_responses = [
        Plan(status="sql", tables=["orders"], sql=bad_sql),
        Plan(status="sql", tables=["orders"], sql=good_sql),
    ]
    plan_call_args: list[str] = []

    async def _plan_call(system, contents):
        plan_call_args.append(contents)
        return plan_responses[len(plan_call_args) - 1]

    good_result = {"columns": ["order_id"], "rows": [("abc123",)], "row_count": 1}
    run_sql_calls = {"n": 0}

    def _run_sql(sql):
        run_sql_calls["n"] += 1
        if run_sql_calls["n"] == 1:
            raise Exception("Binder Error: Referenced column nonexistent_col not found")
        return good_result

    with patch.object(_graph_module, "plan_call", side_effect=_plan_call), \
         patch.object(_graph_module, "run_sql", side_effect=_run_sql):
        g = _fresh_graph()
        out = await g.ainvoke(
            {"question": "List orders"},
            config={"configurable": {"thread_id": "t104"}, "recursion_limit": 25},
        )

    assert out["response"]["type"] == "answer"
    # plan_call was invoked twice (initial + repair)
    assert len(plan_call_args) == 2
    # Repair pass contents must include the error text
    assert "nonexistent_col" in plan_call_args[1] or "error" in plan_call_args[1].lower()


# ---------------------------------------------------------------------------
# 10.5 — "Plot revenue by month" → chart present, summary absent
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_plot_produces_chart_no_summary():
    """Chart is set; needs_summary=False → summary must be absent/None."""
    chart_spec = ChartSpec(kind="bar", x="month", y="revenue", title="Revenue by Month")
    sql_plan = Plan(
        status="sql",
        tables=["order_items", "orders"],
        sql="SELECT 'Jan' AS month, 1000 AS revenue",
        chart=chart_spec,
        needs_summary=False,
    )
    rows    = [("Jan", 1000), ("Feb", 2500)]
    columns = ["month", "revenue"]
    result  = {"columns": columns, "rows": rows, "row_count": 2}
    chart_dict = {"image_base64": "ABC==", "caption": "Revenue by Month", "chart_type": "bar"}

    with patch.object(_graph_module, "plan_call", AsyncMock(return_value=sql_plan)), \
         patch.object(_graph_module, "run_sql", return_value=result), \
         patch.object(_graph_module, "make_chart", return_value=chart_dict):
        g = _fresh_graph()
        out = await g.ainvoke(
            {"question": "Plot revenue by month"},
            config={"configurable": {"thread_id": "t105"}, "recursion_limit": 25},
        )

    resp = out["response"]
    assert resp["type"] == "answer"
    assert resp["chart"] is not None
    assert resp.get("summary") is None


# ---------------------------------------------------------------------------
# 10.6 — "What stands out in sales this quarter?" → summary present
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_analytical_question_produces_summary():
    """needs_summary=True triggers summary_call; summary appears in response."""
    sql_plan = Plan(
        status="sql",
        tables=["order_items"],
        sql="SELECT seller_id, SUM(price) AS revenue FROM order_items GROUP BY seller_id",
        needs_summary=True,
    )
    rows    = [(f"seller_{i}", i * 100) for i in range(25)]
    columns = ["seller_id", "revenue"]
    result  = {"columns": columns, "rows": rows, "row_count": 25}
    summary_text = (
        "Sales this quarter were driven by a handful of top sellers. "
        "The top 5 sellers accounted for over 60% of total revenue. "
        "Electronic categories dominated. Freight costs remained stable. "
        "No seasonal anomalies were detected."
    )

    with patch.object(_graph_module, "plan_call", AsyncMock(return_value=sql_plan)), \
         patch.object(_graph_module, "run_sql", return_value=result), \
         patch.object(_graph_module, "summary_call", AsyncMock(return_value=summary_text)):
        g = _fresh_graph()
        out = await g.ainvoke(
            {"question": "What stands out in sales this quarter?"},
            config={"configurable": {"thread_id": "t106"}, "recursion_limit": 25},
        )

    resp = out["response"]
    assert resp["type"] == "answer"
    assert isinstance(resp.get("summary"), str)
    assert len(resp["summary"]) > 0


# ---------------------------------------------------------------------------
# 10.7 — sqlglot rejects multi-statement SQL from LLM
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sqlglot_rejects_multi_statement():
    """LLM returns 'SELECT 1; DROP TABLE orders' — validate_sql must block it.

    validate_sql rejects multi-statement SQL immediately (step 2).
    After MAX_REPAIR exhaustion the graph emits type='error'.
    run_sql must never be called.
    """
    bad_plan = Plan(
        status="sql",
        tables=["orders"],
        sql="SELECT 1; DROP TABLE orders",
    )

    sql_called = {"n": 0}

    async def _always_bad(system, contents):
        return bad_plan

    def _sentinel_sql(sql):
        sql_called["n"] += 1
        raise AssertionError("run_sql must not be called — validation should block")

    with patch.object(_graph_module, "plan_call", _always_bad), \
         patch.object(_graph_module, "run_sql", _sentinel_sql):
        g = _fresh_graph()
        out = await g.ainvoke(
            {"question": "Show me order counts"},
            config={"configurable": {"thread_id": "t107"}, "recursion_limit": 25},
        )

    # run_sql must never be reached — validate_sql blocks the query first.
    assert sql_called["n"] == 0
    assert out["response"]["type"] in {"error", "refused"}

@pytest.mark.asyncio
async def test_repeated_execution_error_stops_after_two_repairs():
    plan = Plan(status="sql", tables=["orders"], sql="SELECT missing_column FROM orders")
    planner = AsyncMock(return_value=plan)
    with patch.object(_graph_module, "plan_call", planner), patch.object(
        _graph_module, "run_sql", side_effect=ValueError("unknown column")
    ) as query:
        out = await _fresh_graph().ainvoke(
            {"question": "List orders"}, {"configurable": {"thread_id": "repair-limit"}}
        )
    assert planner.await_count == query.call_count == 3
    assert out["response"]["type"] == "error"


@pytest.mark.asyncio
async def test_failed_summary_preserves_chart_and_rows():
    spec = ChartSpec(kind="bar", x="state", y="sales", title="Sales by state")
    plan = Plan(status="sql", tables=[], sql="SELECT 1", chart=spec, needs_summary=True)
    result = {"columns": ["state", "sales"], "rows": [("SP", 10)], "row_count": 1}
    chart = {"image_base64": "ABC==", "caption": spec.title, "chart_type": spec.kind}
    with patch.object(_graph_module, "plan_call", AsyncMock(return_value=plan)), patch.object(
        _graph_module, "run_sql", return_value=result
    ), patch.object(_graph_module, "make_chart", return_value=chart), patch.object(
        _graph_module, "summary_call", AsyncMock(side_effect=TimeoutError)
    ):
        out = await _fresh_graph().ainvoke(
            {"question": "Plot and explain sales"}, {"configurable": {"thread_id": "both"}}
        )
    assert out["response"]["rows"] == result["rows"]
    assert out["response"]["chart"] == chart
    assert out["response"]["summary"] is None
    assert len(out["history"]) == 1
