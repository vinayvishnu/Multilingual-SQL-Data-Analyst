import datetime
import decimal
import io
import logging
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.agent import active_llm_name, create_agent, has_configured_llm
from backend.config import settings
from backend.db_utils import MySQLDB

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Multilingual SQL Data Analyst Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = MySQLDB(
    settings.database_url,
    settings.readonly_database_url,
    db_backend=settings.db_backend,
    sqlite_path=settings.sqlite_path,
)
agent = create_agent(
    settings.database_url,
    settings.readonly_database_url,
    settings.max_sql_retries,
    db_instance=db,
)


def _json_safe(val: Any) -> Any:
    if isinstance(val, decimal.Decimal):
        return float(val)
    if isinstance(val, (datetime.date, datetime.datetime)):
        return val.isoformat()
    return val


@app.get("/")
def read_root():
    return {"status": "ok", "message": "Multilingual SQL Agent API", "dialect": db.dialect}


@app.get("/health")
def health_check():
    tables = db.list_tables()
    return {
        "status": "ok",
        "dialect": db.dialect,
        "llm_ready": has_configured_llm(),
        "llm_model": active_llm_name(),
        "table_count": len(tables),
    }


class UploadResponse(BaseModel):
    table: str
    columns: List[Dict]
    sample_rows: List[List]
    row_count: int
    dialect: str


def _build_upload_response(table_name: str, original_columns: List[str], safe_columns: List[str], row_count: int) -> Dict:
    schema = db.get_schema(table_name)
    columns_info = [
        {"original": orig, "safe": safe, "type": schema.get(safe, "unknown")}
        for orig, safe in zip(original_columns, safe_columns)
    ]
    sample = db.get_sample_rows(table_name, n=5)
    sample_rows = [[_json_safe(v) for v in row] for row in sample]
    return {
        "table": table_name,
        "columns": columns_info,
        "sample_rows": sample_rows,
        "row_count": row_count,
        "dialect": db.dialect,
    }


@app.post("/upload", response_model=UploadResponse)
async def upload_csv(file: UploadFile = File(...)):
    """Upload CSV -> database table. Returns table name, columns, and sample rows."""
    stem = Path(file.filename or "data.csv").stem
    raw_name = f"upload_{stem}"
    table_name = "".join(c for c in raw_name if c.isalnum() or c == "_") or "upload_data"

    contents = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(contents))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV file: {exc}")

    if df.empty:
        raise HTTPException(status_code=400, detail="Uploaded CSV has no rows.")

    try:
        table_name, original_columns, safe_columns = db.ingest_dataframe(df, table_name)
    except Exception as exc:
        logger.error(f"Failed to create table: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))

    return _build_upload_response(table_name, original_columns, safe_columns, len(df))


@app.post("/load-sample", response_model=UploadResponse)
def load_sample_dataset():
    """Load a built-in Indian retail sales sample dataset for instant interview demos."""
    sample_data = [
        {"order_date": "2025-01-15", "region": "North", "city": "Delhi", "category": "Electronics", "product": "Wireless Earbuds", "units_sold": 45, "unit_price": 1999, "revenue": 89955},
        {"order_date": "2025-01-22", "region": "West", "city": "Mumbai", "category": "Apparel", "product": "Cotton Kurta", "units_sold": 80, "unit_price": 899, "revenue": 71920},
        {"order_date": "2025-02-05", "region": "South", "city": "Bengaluru", "category": "Electronics", "product": "Mechanical Keyboard", "units_sold": 30, "unit_price": 3499, "revenue": 104970},
        {"order_date": "2025-02-18", "region": "South", "city": "Chennai", "category": "Home", "product": "Smart LED Bulb", "units_sold": 120, "unit_price": 499, "revenue": 59880},
        {"order_date": "2025-03-04", "region": "East", "city": "Kolkata", "category": "Books", "product": "System Design Guide", "units_sold": 65, "unit_price": 650, "revenue": 42250},
        {"order_date": "2025-03-19", "region": "West", "city": "Pune", "category": "Electronics", "product": "USB-C Hub", "units_sold": 55, "unit_price": 1499, "revenue": 82445},
        {"order_date": "2025-04-08", "region": "North", "city": "Jaipur", "category": "Apparel", "product": "Denim Jacket", "units_sold": 40, "unit_price": 2299, "revenue": 91960},
        {"order_date": "2025-04-25", "region": "South", "city": "Hyderabad", "category": "Home", "product": "Air Purifier Filter", "units_sold": 35, "unit_price": 1799, "revenue": 62965},
        {"order_date": "2025-05-11", "region": "West", "city": "Ahmedabad", "category": "Electronics", "product": "Wireless Earbuds", "units_sold": 70, "unit_price": 1999, "revenue": 139930},
        {"order_date": "2025-05-27", "region": "East", "city": "Bhubaneswar", "category": "Books", "product": "SQL Mastery", "units_sold": 90, "unit_price": 549, "revenue": 49410},
        {"order_date": "2025-06-09", "region": "North", "city": "Lucknow", "category": "Home", "product": "Coffee Maker", "units_sold": 25, "unit_price": 2999, "revenue": 74975},
        {"order_date": "2025-06-21", "region": "South", "city": "Kochi", "category": "Apparel", "product": "Linen Shirt", "units_sold": 60, "unit_price": 1299, "revenue": 77940},
    ]
    df = pd.DataFrame(sample_data)
    table_name, orig_cols, safe_cols = db.ingest_dataframe(df, "upload_retail_sales")
    return _build_upload_response(table_name, orig_cols, safe_cols, len(df))


class QueryRequest(BaseModel):
    question: str
    language: str = "auto"
    table: str = ""


class TraceStepOut(BaseModel):
    node: str
    status: str
    detail: str


class QueryResponse(BaseModel):
    detected_language: str
    sql: str
    data: List[Dict]
    chart_type: str
    explanation: str
    trace: List[TraceStepOut] = []
    retries: int = 0
    error: str = ""


@app.post("/query", response_model=QueryResponse)
def query(req: QueryRequest):
    """Ask a natural-language question -> self-correcting SQL agent -> result + chart + trace."""
    initial_state = {
        "question": req.question,
        "language": req.language,
        "detected_language": req.language,
        "english_question": "",
        "schema": {},
        "sql": "",
        "result_columns": [],
        "results": [],
        "error": "",
        "retry_count": 0,
        "chart_type": "table",
        "explanation": "",
        "table_name": req.table,
        "trace": [],
    }

    result_state = agent.invoke(initial_state)

    data: List[Dict] = []
    cols = result_state.get("result_columns") or []
    if result_state.get("results") and cols:
        data = [
            {col: _json_safe(val) for col, val in zip(cols, row)}
            for row in result_state["results"]
        ]

    return {
        "detected_language": result_state.get("detected_language", "en"),
        "sql": result_state.get("sql", ""),
        "data": data,
        "chart_type": result_state.get("chart_type", "table"),
        "explanation": result_state.get("explanation", ""),
        "trace": result_state.get("trace", []),
        "retries": result_state.get("retry_count", 0),
        "error": result_state.get("error", ""),
    }


@app.get("/tables")
def list_tables():
    """List all available tables with schemas and row counts."""
    return {"tables": db.list_tables(), "dialect": db.dialect}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
