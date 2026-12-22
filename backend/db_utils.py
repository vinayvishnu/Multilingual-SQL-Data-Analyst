import logging
import re
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def sanitize_column_name(col: str, seen: set) -> str:
    """Normalize a CSV column header into a safe SQL identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", str(col).strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = "col"
    if cleaned[0].isdigit():
        cleaned = f"col_{cleaned}"
    base = cleaned
    idx = 1
    while cleaned.lower() in seen:
        cleaned = f"{base}_{idx}"
        idx += 1
    seen.add(cleaned.lower())
    return cleaned


def sanitize_columns(columns: List[str]) -> List[str]:
    seen: set = set()
    return [sanitize_column_name(c, seen) for c in columns]


class MySQLDB:
    """Database manager supporting MySQL 8 (primary/Docker) with automatic SQLite fallback."""

    def __init__(
        self,
        db_url: str,
        readonly_url: str,
        db_backend: str = "auto",
        sqlite_path: str = "sql_agent.db",
    ):
        self.db_url = db_url
        self.readonly_url = readonly_url
        self.sqlite_path = sqlite_path
        self.dialect = "mysql"

        if db_backend == "sqlite":
            self._init_sqlite()
        elif db_backend == "mysql":
            self._init_mysql()
        else:
            try:
                self._init_mysql()
            except Exception as exc:
                logger.warning(
                    f"MySQL unreachable ({exc}). Falling back to zero-setup SQLite at {self.sqlite_path}."
                )
                self._init_sqlite()

    def _init_mysql(self) -> None:
        self.engine = self._create_engine(self.db_url)
        self.readonly_engine = self._create_engine(self.readonly_url)
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        self.dialect = "mysql"
        logger.info("Connected to MySQL database")

    def _init_sqlite(self) -> None:
        db_file = Path(self.sqlite_path).resolve()
        db_file.parent.mkdir(parents=True, exist_ok=True)
        # Ensure the database file exists before opening a read-only URI connection.
        db_file.touch(exist_ok=True)
        rw_url = f"sqlite:///{db_file.as_posix()}"
        ro_url = f"sqlite:///file:{db_file.as_posix()}?mode=ro&uri=true"
        self.engine = create_engine(rw_url, future=True)
        self.readonly_engine = create_engine(ro_url, future=True)
        self.dialect = "sqlite"
        logger.info(f"Initialized SQLite database at {db_file}")

    def _create_engine(self, url: str) -> Engine:
        return create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 3},
            future=True,
        )

    def _validate_table_name(self, table_name: str) -> str:
        safe = re.sub(r"[^a-zA-Z0-9_]", "_", table_name)
        if not safe:
            raise ValueError("Invalid table name")
        return safe

    def ingest_dataframe(self, df: pd.DataFrame, table_name: str) -> Tuple[str, List[str], List[str]]:
        """Load a DataFrame into the active database and return (table_name, original_cols, safe_cols)."""
        table_name = self._validate_table_name(table_name)
        original_columns = [str(c) for c in df.columns]
        safe_columns = sanitize_columns(original_columns)
        df = df.copy()
        df.columns = safe_columns

        with self.engine.begin() as conn:
            df.to_sql(
                table_name,
                conn,
                if_exists="replace",
                index=False,
                chunksize=5000,
                method="multi" if self.dialect == "mysql" else None,
            )
        logger.info(f"Ingested {len(df)} rows into {table_name} ({self.dialect})")
        return table_name, original_columns, safe_columns

    def create_table_from_csv(self, csv_path: str, table_name: str, chunksize: int = 10000) -> str:
        """Stream CSV in chunks and create/replace database table."""
        table_name = self._validate_table_name(table_name)
        logger.info(f"Creating table {table_name} from {csv_path}")
        df_chunks = pd.read_csv(csv_path, chunksize=chunksize)
        first_chunk = True
        safe_columns: List[str] = []
        with self.engine.begin() as conn:
            for chunk in df_chunks:
                if first_chunk:
                    safe_columns = sanitize_columns([str(c) for c in chunk.columns])
                chunk.columns = safe_columns
                chunk.to_sql(
                    table_name,
                    conn,
                    if_exists="replace" if first_chunk else "append",
                    index=False,
                    method="multi" if self.dialect == "mysql" else None,
                )
                first_chunk = False
        logger.info(f"Table {table_name} created/updated")
        return table_name

    def list_tables(self) -> List[Dict]:
        """List available tables with their columns and row counts."""
        if self.dialect == "mysql":
            query = text(
                """
                SELECT TABLE_NAME
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                ORDER BY TABLE_NAME
                """
            )
        else:
            query = text(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            )

        with self.engine.connect() as conn:
            table_names = [row[0] for row in conn.execute(query).fetchall()]

        tables = []
        for name in table_names:
            schema = self.get_schema(name)
            with self.engine.connect() as conn:
                count_res = conn.execute(text(f"SELECT COUNT(*) FROM {self._quote_ident(name)}")).scalar()
            tables.append(
                {
                    "table": name,
                    "row_count": int(count_res or 0),
                    "columns": [
                        {"original": col, "safe": col, "type": dtype}
                        for col, dtype in schema.items()
                    ],
                }
            )
        return tables

    def _quote_ident(self, ident: str) -> str:
        safe = self._validate_table_name(ident)
        return f"`{safe}`" if self.dialect == "mysql" else f'"{safe}"'

    def get_schema(self, table_name: str) -> Dict[str, str]:
        """Fetch column names and data types for a table."""
        safe_table = self._validate_table_name(table_name)
        if self.dialect == "mysql":
            query = text(
                """
                SELECT COLUMN_NAME, DATA_TYPE
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table_name
                ORDER BY ORDINAL_POSITION
                """
            )
            with self.engine.connect() as conn:
                result = conn.execute(query, {"table_name": safe_table}).fetchall()
            return {row[0]: row[1] for row in result}

        query = text(f'PRAGMA table_info("{safe_table}")')
        with self.engine.connect() as conn:
            result = conn.execute(query).fetchall()
        return {row[1]: (row[2] or "TEXT") for row in result}

    def get_sample_rows(self, table_name: str, n: int = 5) -> List[Tuple]:
        """Fetch sample rows for LLM context."""
        quoted = self._quote_ident(table_name)
        query = text(f"SELECT * FROM {quoted} LIMIT :limit")
        with self.engine.connect() as conn:
            result = conn.execute(query, {"limit": n}).fetchall()
        return [tuple(row) for row in result]

    def execute_sql(self, sql: str) -> Tuple[List[str], List[Tuple]]:
        """Execute SELECT SQL via read-only connection and return (columns, rows)."""
        with self.readonly_engine.connect() as conn:
            result = conn.execute(text(sql))
            columns = list(result.keys())
            rows = [tuple(row) for row in result.fetchall()]
            return columns, rows

    def close(self):
        self.engine.dispose()
        self.readonly_engine.dispose()
