import os
from typing import Optional, Literal

import google.genai as genai
from google.genai.types import GenerateContentConfig
from pydantic import BaseModel

from app.config import MODEL, SAMPLE_ROWS

_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
if not _key:
    raise ValueError("Neither GEMINI_API_KEY nor GOOGLE_API_KEY environment variable is set.")
client = genai.Client(api_key=_key, http_options={
    "api_version": "v1beta",
    "timeout": 10000,  # milliseconds per HTTP attempt
    "retry_options": {"attempts": 2, "initial_delay": 0.25},
})


class ChartSpec(BaseModel):
    kind: Literal["bar", "line", "scatter", "pie", "hist"]
    x: str
    y: Optional[str] = None
    color: Optional[str] = None
    title: str


class Plan(BaseModel):
    status: Literal["sql", "clarify", "refuse"]
    tables: list[str]
    sql: Optional[str] = None
    chart: Optional[ChartSpec] = None
    needs_summary: bool = False
    clarifying_question: Optional[str] = None
    refusal_reason: Optional[str] = None


async def plan_call(system: str, contents: str) -> Plan:
    response = await client.aio.models.generate_content(
        model=MODEL,
        contents=contents,
        config=GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=Plan,
        ),
    )
    return Plan.model_validate_json(response.text)


async def summary_call(question: str, columns: list, sample: list, total: int) -> str:
    prompt = (
        f"The user asked: {question}\n\n"
        f"The query returned {total} row(s) in total. "
        f"Here are up to {SAMPLE_ROWS} sample rows:\n"
        f"Columns: {columns}\n"
        f"Rows:\n"
        + "\n".join(str(row) for row in sample[:SAMPLE_ROWS])
        + "\n\n"
        "Write a plain-text summary of 3–5 sentences covering the key findings "
        "from this data. Do not use bullet points or headers — just prose."
    )
    response = await client.aio.models.generate_content(
        model=MODEL,
        contents=prompt,
    )
    return response.text
