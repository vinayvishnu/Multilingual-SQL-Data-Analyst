import logging
from typing import Dict, List, Optional, Tuple, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, StateGraph

from backend.config import settings
from backend.db_utils import MySQLDB
from backend.language import LANGUAGES, detect_language_script, language_label
from backend.security import clean_llm_sql, validate_sql

logger = logging.getLogger(__name__)


class TraceStep(TypedDict):
    node: str
    status: str
    detail: str


class AgentState(TypedDict):
    question: str
    language: str
    detected_language: str
    english_question: str
    schema: Dict[str, str]
    sql: str
    result_columns: List[str]
    results: List[Tuple]
    error: str
    retry_count: int
    chart_type: str
    explanation: str
    table_name: str
    trace: List[TraceStep]


_llm_cache: dict = {}


def has_configured_llm() -> bool:
    return bool((settings.gemini_api_key or "").strip() or (settings.groq_api_key or "").strip())


def active_llm_name() -> str:
    provider = (settings.llm_provider or "auto").lower()
    has_gemini = bool((settings.gemini_api_key or "").strip())
    has_groq = bool((settings.groq_api_key or "").strip())
    if provider == "gemini" and has_gemini:
        return "Gemini 3.8 Flash"
    if provider == "groq" and has_groq:
        return "Groq Llama 3.3 70B"
    if has_gemini:
        return "Gemini 3.8 Flash"
    if has_groq:
        return "Groq Llama 3.3 70B"
    return "Not configured"


def _build_llm(provider_name: str):
    """Build a chat model for a specific provider ('gemini' or 'groq')."""
    if provider_name == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model="gemini-3.8-flash",
            google_api_key=settings.gemini_api_key,
            temperature=0,
        )
    from langchain_groq import ChatGroq

    return ChatGroq(
        model="llama-3.3-70b-versatile",
        groq_api_key=settings.groq_api_key,
        temperature=0,
    )


def _get_llm_chain():
    """Return ordered list of (name, llm) candidates based on LLM_PROVIDER and available keys."""
    if _llm_cache.get("chain"):
        return _llm_cache["chain"]

    provider = (settings.llm_provider or "auto").lower()
    has_gemini = bool((settings.gemini_api_key or "").strip())
    has_groq = bool((settings.groq_api_key or "").strip())

    if not has_gemini and not has_groq:
        raise RuntimeError(
            "No LLM API key configured. Add GEMINI_API_KEY or GROQ_API_KEY in backend/.env."
        )

    order = []
    if provider == "groq":
        if has_groq:
            order.append("groq")
        if has_gemini:
            order.append("gemini")
    else:
        if has_gemini:
            order.append("gemini")
        if has_groq:
            order.append("groq")

    chain = [(name, _build_llm(name)) for name in order]
    _llm_cache["chain"] = chain
    return chain


def _llm_complete(prompt: str) -> Tuple[str, str]:
    """Call the LLM with automatic failover across configured providers."""
    try:
        chain = _get_llm_chain()
    except Exception as exc:
        logger.error(f"LLM setup failed: {exc}")
        return "", str(exc)

    last_err = ""
    for name, llm in chain:
        try:
            resp = llm.invoke(prompt)
            content = getattr(resp, "content", str(resp))
            if isinstance(content, list):
                content = "".join(
                    part.get("text", "") if isinstance(part, dict) else str(part)
                    for part in content
                )
            text = str(content).strip()
            if text:
                return text, ""
        except Exception as exc:
            last_err = str(exc)
            logger.warning(f"LLM provider '{name}' failed: {exc}. Trying fallback if available.")

    return "", last_err or "All LLM providers returned empty responses."


def _append_trace(state: AgentState, node: str, status: str, detail: str) -> List[TraceStep]:
    trace = list(state.get("trace") or [])
    trace.append({"node": node, "status": status, "detail": detail})
    return trace


def _build_context(db_inst: MySQLDB, table_name: str) -> str:
    schema = db_inst.get_schema(table_name)
    samples = db_inst.get_sample_rows(table_name, n=5)
    quote = "`" if db_inst.dialect == "mysql" else '"'
    lines = ["SCHEMA:"]
    for col, dtype in schema.items():
        lines.append(f"  - {quote}{col}{quote} ({dtype})")
    lines.append("SAMPLE ROWS:")
    for row in samples:
        lines.append("  - " + " | ".join(str(v) for v in row))
    return "\n".join(lines)


def _infer_chart_type(columns: List[str], rows: List[Tuple]) -> str:
    if not rows or not columns or len(columns) < 2:
        return "table"
    time_hints = ("date", "month", "year", "day", "week", "quarter", "time")
    first_col = columns[0].lower()
    if any(hint in first_col for hint in time_hints):
        return "line"
    if len(columns) == 2 and 1 < len(rows) <= 6:
        return "pie"
    if len(rows) <= 50:
        return "bar"
    return "table"


db: Optional[MySQLDB] = None


def create_agent(
    db_url: str,
    readonly_url: str,
    max_retries: int = 3,
    db_instance: Optional[MySQLDB] = None,
):
    global db
    db = db_instance or MySQLDB(
        db_url,
        readonly_url,
        db_backend=settings.db_backend,
        sqlite_path=settings.sqlite_path,
    )

    def detect_language(state: AgentState, config: RunnableConfig) -> AgentState:
        detected_code = detect_language_script(state["question"])
        requested = (state.get("language") or "auto").strip()
        effective = (
            detected_code
            if requested in ("", "auto")
            else (requested if (requested in LANGUAGES or requested == "romanized") else detected_code)
        )
        state["detected_language"] = detected_code
        state["language"] = effective
        state["trace"] = _append_trace(
            state,
            "detect_language",
            "ok",
            f"Detected {language_label(detected_code)} (using {language_label(effective)})",
        )
        return state

    def normalize(state: AgentState, config: RunnableConfig) -> AgentState:
        if state["language"] == "en":
            state["english_question"] = state["question"]
            state["trace"] = _append_trace(
                state, "normalize", "ok", "English input — no translation needed"
            )
            return state

        lang_label = language_label(state["language"])
        prompt = (
            f"Translate the following analytics question from {lang_label} into clear English. "
            "Preserve proper nouns, product names, category names, numbers, and date references.\n"
            f"Question: {state['question']}\nEnglish:"
        )
        translated, err = _llm_complete(prompt)
        if err:
            state["english_question"] = state["question"]
            state["error"] = err
            state["trace"] = _append_trace(state, "normalize", "error", err)
            return state

        state["english_question"] = translated or state["question"]
        state["trace"] = _append_trace(
            state, "normalize", "ok", f'Normalized: "{state["english_question"]}"'
        )
        return state

    def generate_sql(state: AgentState, config: RunnableConfig) -> AgentState:
        assert db is not None
        if not state.get("table_name"):
            state["error"] = "No table selected. Upload a CSV or load the sample dataset first."
            state["trace"] = _append_trace(state, "generate_sql", "error", state["error"])
            return state

        state["schema"] = db.get_schema(state["table_name"])
        if not state["schema"]:
            state["error"] = f"Table '{state['table_name']}' was not found."
            state["trace"] = _append_trace(state, "generate_sql", "error", state["error"])
            return state

        context = _build_context(db, state["table_name"])
        dialect_label = "MySQL 8" if db.dialect == "mysql" else "SQLite"
        quote_hint = "backticks (`col`)" if db.dialect == "mysql" else 'double quotes ("col")'

        prompt = (
            f"You are an expert {dialect_label} data analyst. Write ONE valid read-only SELECT query "
            f"using {quote_hint} around identifiers for table `{state['table_name']}`.\n"
            "Return ONLY the raw SQL statement (no markdown, no explanation).\n"
            "Give aggregate expressions clear aliases like `total_revenue` or `order_count`.\n\n"
            f"{context}\n\n"
            f"Question: {state['english_question']}\nSQL:"
        )
        raw_sql, err = _llm_complete(prompt)
        if err:
            state["error"] = err
            state["sql"] = ""
            state["trace"] = _append_trace(state, "generate_sql", "error", err)
            return state

        state["sql"] = clean_llm_sql(raw_sql)
        state["error"] = ""
        state["trace"] = _append_trace(
            state, "generate_sql", "ok", f"Drafted SQL ({dialect_label})"
        )
        return state

    def validate(state: AgentState, config: RunnableConfig) -> AgentState:
        assert db is not None
        if not state.get("sql"):
            if not state.get("error"):
                state["error"] = "No SQL generated."
            state["trace"] = _append_trace(state, "validate", "error", state["error"])
            return state

        is_valid, error_msg, cleaned_sql = validate_sql(
            state["sql"], settings.max_rows, dialect=db.dialect
        )
        if not is_valid:
            state["error"] = error_msg
            state["trace"] = _append_trace(state, "validate", "error", error_msg)
            return state

        state["sql"] = cleaned_sql
        state["error"] = ""
        state["trace"] = _append_trace(
            state, "validate", "ok", "AST validated (read-only SELECT + LIMIT enforced)"
        )
        return state

    def execute_sql(state: AgentState, config: RunnableConfig) -> AgentState:
        assert db is not None
        try:
            cols, rows = db.execute_sql(state["sql"])
            state["result_columns"] = cols
            state["results"] = rows
            state["error"] = ""
            state["trace"] = _append_trace(
                state,
                "execute_sql",
                "ok",
                f"Executed on read-only connection → {len(rows)} row(s)",
            )
        except Exception as exc:
            state["error"] = str(exc)
            state["result_columns"] = []
            state["results"] = []
            state["trace"] = _append_trace(state, "execute_sql", "error", str(exc))
        return state

    def fix_error(state: AgentState, config: RunnableConfig) -> AgentState:
        assert db is not None
        state["retry_count"] = state.get("retry_count", 0) + 1
        context = _build_context(db, state["table_name"])
        dialect_label = "MySQL 8" if db.dialect == "mysql" else "SQLite"
        quote_hint = "backticks (`col`)" if db.dialect == "mysql" else 'double quotes ("col")'

        prompt = (
            f"The following {dialect_label} SQL failed with error:\n{state['error']}\n\n"
            f"Failed SQL:\n{state['sql']}\n\n"
            f"{context}\n\n"
            f"Fix the query for question: {state['english_question']}\n"
            f"Return ONLY one corrected SELECT statement using {quote_hint}. SQL:"
        )
        fixed_sql, err = _llm_complete(prompt)
        if err:
            state["error"] = err
            state["trace"] = _append_trace(
                state, "fix_error", "error", f"Retry {state['retry_count']} failed: {err}"
            )
            return state

        state["sql"] = clean_llm_sql(fixed_sql)
        state["error"] = ""
        state["trace"] = _append_trace(
            state,
            "fix_error",
            "retry",
            f"Self-correction attempt #{state['retry_count']} generated revised SQL",
        )
        return state

    def format_response(state: AgentState, config: RunnableConfig) -> AgentState:
        cols = state.get("result_columns") or []
        rows = state.get("results") or []
        lang_label = language_label(state["language"])

        if state.get("error"):
            state["chart_type"] = "table"
            state["explanation"] = f"Query could not complete: {state['error']}"
            state["trace"] = _append_trace(
                state, "format_response", "error", "Finished with error"
            )
            return state

        state["chart_type"] = _infer_chart_type(cols, rows)

        if not rows:
            state["explanation"] = f"No matching rows found ({lang_label})."
            state["trace"] = _append_trace(
                state, "format_response", "ok", "Empty result set formatted"
            )
            return state

        preview = [dict(zip(cols, r)) for r in rows[:5]]
        summary_prompt = (
            f"You are a concise data analyst. Summarize the query result in 1-2 short sentences in {lang_label}.\n"
            f"User question: {state['question']}\n"
            f"Total rows returned: {len(rows)}\n"
            f"Top rows: {preview}\nSummary:"
        )
        insight, err = _llm_complete(summary_prompt)
        state["explanation"] = (
            insight if (insight and not err) else f"Found {len(rows)} rows ({lang_label})."
        )
        state["trace"] = _append_trace(
            state,
            "format_response",
            "ok",
            f"Selected '{state['chart_type']}' visualization & localized insight",
        )
        return state

    workflow = StateGraph(AgentState)
    workflow.add_node("detect_language", detect_language)
    workflow.add_node("normalize", normalize)
    workflow.add_node("generate_sql", generate_sql)
    workflow.add_node("validate", validate)
    workflow.add_node("execute_sql", execute_sql)
    workflow.add_node("fix_error", fix_error)
    workflow.add_node("format_response", format_response)

    workflow.set_entry_point("detect_language")
    workflow.add_edge("detect_language", "normalize")
    workflow.add_conditional_edges(
        "normalize",
        lambda s: "format" if s.get("error") else "generate",
        {"generate": "generate_sql", "format": "format_response"},
    )
    workflow.add_conditional_edges(
        "generate_sql",
        lambda s: "format" if s.get("error") else "validate",
        {"validate": "validate", "format": "format_response"},
    )
    workflow.add_conditional_edges(
        "validate",
        lambda s: "execute"
        if not s.get("error")
        else ("fix" if s.get("retry_count", 0) < max_retries else "format"),
        {"execute": "execute_sql", "fix": "fix_error", "format": "format_response"},
    )
    workflow.add_conditional_edges(
        "execute_sql",
        lambda s: "format"
        if not s.get("error")
        else ("fix" if s.get("retry_count", 0) < max_retries else "format"),
        {"format": "format_response", "fix": "fix_error"},
    )
    workflow.add_conditional_edges(
        "fix_error",
        lambda s: "format" if s.get("error") else "validate",
        {"validate": "validate", "format": "format_response"},
    )
    workflow.add_edge("format_response", END)

    return workflow.compile()
