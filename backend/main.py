import json
import os
import re
from pathlib import Path
from typing import Any

import pymysql
import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError


load_dotenv(Path(__file__).with_name(".env"))

app = FastAPI(title="QueryCraft AI API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

TABLE_NAMES = ("departments", "employees")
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
    r"\b(?:DROP|DELETE|UPDATE|INSERT|ALTER|TRUNCATE)\b", re.IGNORECASE
)
SQL_COMMENT_MARKERS = ("--", "#", "/*", "*/")


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class GeneratedSQL(BaseModel):
    sqlQuery: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    conceptsUsed: list[str]


def get_db_connection() -> pymysql.connections.Connection:
    config = {
        "host": os.getenv("DB_HOST"),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME"),
        "cursorclass": pymysql.cursors.DictCursor,
        "connect_timeout": 3,
    }
    if not config["host"] or not config["user"] or not config["database"]:
        raise HTTPException(
            status_code=503,
            detail="Database configuration is incomplete. Check the backend .env file.",
        )

    try:
        return pymysql.connect(**config)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


def validate_select_query(sql_query: str) -> str:
    query = sql_query.strip()
    if not re.match(r"^SELECT\b", query, re.IGNORECASE):
        raise HTTPException(
            status_code=400, detail="Only SELECT queries are allowed."
        )
    if DANGEROUS_SQL_KEYWORDS.search(query):
        raise HTTPException(
            status_code=400, detail="The generated query contains a blocked SQL keyword."
        )
    if any(marker in query for marker in SQL_COMMENT_MARKERS):
        raise HTTPException(
            status_code=400, detail="SQL comments are not allowed in generated queries."
        )

    statement = query[:-1].rstrip() if query.endswith(";") else query
    if ";" in statement:
        raise HTTPException(
            status_code=400, detail="Only one SQL statement is allowed."
        )
    if re.search(r"\bINTO\b|:=|@", statement, re.IGNORECASE):
        raise HTTPException(
            status_code=400,
            detail="SELECT queries that assign values or write output are not allowed.",
        )
    if re.search(r"\bFOR\s+UPDATE\b|\bLOCK\s+IN\s+SHARE\s+MODE\b", statement, re.IGNORECASE):
        raise HTTPException(
            status_code=400, detail="Locking SELECT queries are not allowed."
        )
    return statement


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
            detail="GEMINI_API_KEY is missing from the backend .env file.",
        )

    schema_response = get_schema()
    prompt = (
        f"Database schema:\n{json.dumps(schema_response['tables'], default=str)}"
        f"\n\nUser question:\n{request.question}"
    )
    try:
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-3.5-flash-lite:generateContent?key={api_key}",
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
            print(error_response.status_code)
            print(error_response.text)
            raise HTTPException(
                status_code=502,
                detail=f"Gemini API error: {error_response.text}",
            ) from exc
        raise HTTPException(
            status_code=502, detail="The Gemini API request failed."
        ) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502, detail="The Gemini API request failed."
        ) from exc

    try:
        response_text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (IndexError, KeyError, TypeError, ValueError) as exc:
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
        raise HTTPException(
            status_code=502,
            detail="Gemini returned a response that did not match the required JSON format.",
        ) from exc

    safe_query = validate_select_query(generated.sqlQuery)
    connection = get_db_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute("SET TRANSACTION READ ONLY")
        connection.begin()
        cursor.execute(safe_query)
        results = cursor.fetchall()
    except pymysql.MySQLError as exc:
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
