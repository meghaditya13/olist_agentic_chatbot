"""DuckDB query execution and Plotly chart rendering for the Olist agent."""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from threading import Timer
from typing import Optional

import duckdb
import pandas as pd
import plotly.express as px

from app.llm import ChartSpec

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).parent.parent / "data"

_CSV_TABLES: dict[str, str] = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "product_category_name_translation": "product_category_name_translation.csv",
}


def _build_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(database=":memory:", read_only=False)
    for table_name, csv_filename in _CSV_TABLES.items():
        csv_path = _DATA_DIR / csv_filename
        con.execute(
            f"CREATE TABLE {table_name} AS SELECT * FROM read_csv_auto('{csv_path.as_posix()}')"
        )
    return con


_CON = _build_connection()


def run_sql(sql: str) -> dict:
    """Execute *sql* against the Olist CSV data and return the results.

    Tables are loaded once at startup. Each worker uses its own cursor.
    """
    with _CON.cursor() as cursor:
        timer = Timer(15, cursor.interrupt)
        timer.start()
        try:
            result = cursor.execute(sql)
            columns = [desc[0] for desc in result.description]
            rows = result.fetchall()
        except duckdb.InterruptException as exc:
            raise TimeoutError("DuckDB query exceeded 15 seconds") from exc
        finally:
            timer.cancel()
            timer.join()
    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
    }


def make_chart(
    rows: list,
    columns: list,
    chart_spec: Optional[ChartSpec],
) -> dict | None:
    """Render a Plotly chart from SQL result data.

    Parameters
    ----------
    rows:       list of row tuples returned by ``run_sql``
    columns:    list of column-name strings returned by ``run_sql``
    chart_spec: a ``ChartSpec`` instance describing the chart, or ``None``

    Returns
    -------
    A dict with keys ``image_base64``, ``caption``, and ``chart_type`` on
    success, or ``None`` if ``chart_spec`` is ``None`` or any error occurs.
    """
    if chart_spec is None:
        return None

    try:
        df = pd.DataFrame(rows, columns=columns)

        kind = chart_spec.kind
        options = {"color": chart_spec.color, "title": chart_spec.title}
        if kind == "pie":
            fig = px.pie(df, names=chart_spec.x, values=chart_spec.y, **options)
        elif kind == "hist":
            fig = px.histogram(df, x=chart_spec.x, **options)
        else:
            plot = {"bar": px.bar, "line": px.line, "scatter": px.scatter}[kind]
            fig = plot(df, x=chart_spec.x, y=chart_spec.y, **options)

        img_bytes = fig.to_image(format="png")
        img_base64 = base64.b64encode(img_bytes).decode()

        return {
            "image_base64": img_base64,
            "caption": chart_spec.title,
            "chart_type": chart_spec.kind,
        }

    except Exception:
        logger.exception("Could not render %s chart", chart_spec.kind)
        return None
