import os

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
DIALECT = "duckdb"
MAX_CLARIFY = 3
MAX_REPAIR = 2
SAMPLE_ROWS = 20
MAX_ROWS = 500
