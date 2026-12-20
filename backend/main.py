import json
import logging
import os
import re
import ssl
from pathlib import Path
from typing import Any

import pymysql
import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError, field_validator


load_dotenv(Path(__file__).with_name(".env"))

logger = logging.getLogger("querycraft")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="QueryCraft AI API")

raw_origins = os.getenv("ALLOWED_ORIGINS", "*").strip()
allowed_origins = (
    ["*"]
    if not raw_origins or raw_origins == "*"
    else [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)

TABLE_NAMES = ("departments", "employees")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
SYSTEM_PROMPT = """You convert natural-language questions into MySQL SELECT queries.
Use only the supplied database schema and only the departments and employees tables.
Return ONLY a valid JSON object with exactly these fields:
{
  "sqlQuery": "SELECT ...",
  "explanation": "Clear beginner-friendly explanation of the query",
  "conceptsUsed": ["JOIN", "WHERE"]
}
Do not include Markdown fences or any text outside the JSON object. Generate one
read-only SELECT statement only. Never generate INSERT, UPDATE, DELETE, DROP,
ALTER, TRUNCATE, or any other statement that changes data or database structure."""
DANGEROUS_SQL_KEYWORDS = re.compile(
    r"\b(?:DROP|DELETE|UPDATE|INSERT|ALTER|TRUNCATE|CREATE|REPLACE|GRANT|REVOKE|"
    r"CALL|EXECUTE|PREPARE|DEALLOCATE|LOAD|HANDLER|SHUTDOWN|SET|SLEEP|BENCHMARK|"
    r"LOAD_FILE|OUTFILE|DUMPFILE)\b",
    re.IGNORECASE,
)
SYSTEM_SCHEMA_PATTERN = re.compile(
    r"`?\b(?:INFORMATION_SCHEMA|PERFORMANCE_SCHEMA|MYSQL|SYS)\b`?\s*\.",
    re.IGNORECASE,
)
SQL_COMMENT_MARKERS = ("--", "#", "/*", "*/")


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Question must not be blank.")
        return trimmed


class GeneratedSQL(BaseModel):
    sqlQuery: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    conceptsUsed: list[str]


def _parse_bool(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on", "required"}


def get_db_connection() -> pymysql.connections.Connection:
    host = os.getenv("DB_HOST")
    user = os.getenv("DB_USER")
    database = os.getenv("DB_NAME")
    if not host or not user or not database:
        raise HTTPException(
            status_code=503,
            detail="Database configuration is incomplete. Set DB_HOST, DB_USER, DB_PASSWORD, and DB_NAME.",
        )

    raw_port = os.getenv("DB_PORT", "3306").strip()
    try:
        port = int(raw_port)
        if not (1 <= port <= 65535):
            raise ValueError("Port out of range")
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database configuration is invalid: DB_PORT must be a number between 1 and 65535.",
        ) from exc

    config: dict[str, Any] = {
        "host": host,
        "port": port,
        "user": user,
        "password": os.getenv("DB_PASSWORD", ""),
        "database": database,
        "cursorclass": pymysql.cursors.DictCursor,
        "connect_timeout": 10,
        "read_timeout": 15,
        "write_timeout": 15,
    }

    ssl_ca = os.getenv("DB_SSL_CA", "").strip()
    if ssl_ca:
        config["ssl"] = ssl.create_default_context(cafile=ssl_ca)
    elif _parse_bool(os.getenv("DB_SSL")):
        config["ssl"] = ssl.create_default_context()

    try:
        return pymysql.connect(**config)
    except Exception as exc:
        logger.exception("Database connection failed (host=%s, port=%s, db=%s)", host, port, database)
        raise HTTPException(
            status_code=503,
            detail="Could not connect to the database. Verify that the MySQL server is reachable and credentials are configured.",
        ) from exc


def _strip_sql_strings(sql: str) -> str:
    """Replace single- and double-quoted string literals with '' to avoid false positives."""
    output: list[str] = []
    i = 0
    length = len(sql)
    while i < length:
        ch = sql[i]
        if ch in ("'", '"'):
            quote = ch
            output.append("''")
            i += 1
            closed = False
            while i < length:
                curr = sql[i]
                if curr == "\\":
                    i += 2
                    continue
                if curr == quote:
                    if i + 1 < length and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                raise HTTPException(
                    status_code=400, detail="The generated query contains an unclosed string literal."
                )
        else:
            output.append(ch)
            i += 1
    return "".join(output)


def validate_select_query(sql_query: str) -> str:
    query = sql_query.strip()
    if not re.match(r"^SELECT\b", query, re.IGNORECASE):
        raise HTTPException(
            status_code=400, detail="Only SELECT queries are allowed."
        )

    statement = query[:-1].rstrip() if query.endswith(";") else query
    unquoted = _strip_sql_strings(statement)

    if any(marker in unquoted for marker in SQL_COMMENT_MARKERS):
        raise HTTPException(
            status_code=400, detail="SQL comments are not allowed in generated queries."
        )
    if ";" in unquoted:
        raise HTTPException(
            status_code=400, detail="Only one SQL statement is allowed."
        )
    if DANGEROUS_SQL_KEYWORDS.search(unquoted):
        raise HTTPException(
            status_code=400, detail="The generated query contains a blocked SQL keyword."
        )
    if SYSTEM_SCHEMA_PATTERN.search(unquoted):
        raise HTTPException(
            status_code=400, detail="System schema queries are not allowed."
        )
    if re.search(r"\bINTO\b|:=|@", unquoted, re.IGNORECASE):
        raise HTTPException(
            status_code=400,
            detail="SELECT queries that assign values or write output are not allowed.",
        )
    if re.search(
        r"\bFOR\s+(?:UPDATE|SHARE)\b|\bLOCK\s+IN\s+SHARE\s+MODE\b",
        unquoted,
        re.IGNORECASE,
    ):
        raise HTTPException(
            status_code=400, detail="Locking SELECT queries are not allowed."
        )
    return statement


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "QueryCraft AI API", "status": "ok"}


@app.get("/api/health")
def health_check() -> dict[str, str]:
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except pymysql.MySQLError as exc:
        logger.exception("Database health check failed")
        raise HTTPException(
            status_code=503, detail="Database health check failed."
        ) from exc
    finally:
        connection.close()
    return {"status": "ok", "database": "connected"}


@app.get("/api/schema")
def get_schema() -> dict[str, dict[str, list[dict[str, Any]]]]:
    connection = get_db_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE,
                   COLUMN_KEY, COLUMN_DEFAULT, EXTRA
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN (%s, %s)
            ORDER BY FIELD(TABLE_NAME, %s, %s), ORDINAL_POSITION
            """,
            (os.getenv("DB_NAME"), *TABLE_NAMES, *TABLE_NAMES),
        )
        schema: dict[str, list[dict[str, Any]]] = {
            table_name: [] for table_name in TABLE_NAMES
        }
        for column in cursor.fetchall():
            table_name = column.pop("TABLE_NAME")
            schema[table_name].append(
                {
                    "name": column["COLUMN_NAME"],
                    "type": column["COLUMN_TYPE"],
                    "nullable": column["IS_NULLABLE"] == "YES",
                    "key": column["COLUMN_KEY"],
                    "default": column["COLUMN_DEFAULT"],
                    "extra": column["EXTRA"],
                }
            )
        if any(not columns for columns in schema.values()):
            raise HTTPException(
                status_code=503,
                detail="Expected tables were not found. Run schema.sql against the configured database.",
            )
        return {"tables": schema}
    except pymysql.MySQLError as exc:
        logger.exception("Could not read database schema")
        raise HTTPException(
            status_code=503, detail="Could not read the database schema."
        ) from exc
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


@app.post("/api/generate-sql")
def generate_sql(request: QuestionRequest) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY is missing from the backend environment.",
        )

    schema_response = get_schema()
    prompt = (
        f"Database schema:\n{json.dumps(schema_response['tables'], default=str)}"
        f"\n\nUser question:\n{request.question}"
    )
    try:
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{GEMINI_MODEL}:generateContent",
            headers={"x-goog-api-key": api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "temperature": 0,
                },
            },
            timeout=30,
        )
        response.raise_for_status()
    except requests.HTTPError as exc:
        error_response = exc.response
        if error_response is not None:
            logger.error(
                "Gemini API HTTP error %s: %s",
                error_response.status_code,
                error_response.text,
            )
            if error_response.status_code == 429:
                raise HTTPException(
                    status_code=429,
                    detail="Gemini API rate limit reached. Please wait a moment and try again.",
                ) from exc
        else:
            logger.exception("Gemini API HTTP error with no response")
        raise HTTPException(
            status_code=502, detail="The Gemini API request failed."
        ) from exc
    except requests.RequestException as exc:
        logger.exception("Gemini API request failed")
        raise HTTPException(
            status_code=502, detail="The Gemini API request failed."
        ) from exc

    try:
        response_text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        logger.error("Unexpected Gemini API response structure")
        raise HTTPException(
            status_code=502, detail="Gemini returned an empty response."
        ) from exc
    if not response_text:
        raise HTTPException(
            status_code=502, detail="Gemini returned an empty response."
        )
    try:
        generated = GeneratedSQL.model_validate_json(response_text)
    except ValidationError as exc:
        logger.error("Gemini response failed schema validation: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="Gemini returned a response that did not match the required JSON format.",
        ) from exc

    safe_query = validate_select_query(generated.sqlQuery)
    connection = get_db_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        try:
            cursor.execute("SET TRANSACTION READ ONLY")
        except pymysql.MySQLError as exc:
            error_text = str(exc).lower()
            if any(
                token in error_text
                for token in ("read only", "noop", "not supported", "unsupported")
            ):
                logger.warning(
                    "SET TRANSACTION READ ONLY is not supported by this database (%s); "
                    "continuing with validated SELECT query.",
                    exc,
                )
            else:
                raise
        connection.begin()
        cursor.execute(safe_query)
        results = list(cursor.fetchall())
    except pymysql.MySQLError as exc:
        logger.exception("Failed to execute generated SQL: %s", safe_query)
        raise HTTPException(
            status_code=400,
            detail="The generated SELECT query could not be executed against the configured database.",
        ) from exc
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()

    return {
        "sqlQuery": safe_query,
        "explanation": generated.explanation,
        "conceptsUsed": generated.conceptsUsed,
        "results": results,
    }
