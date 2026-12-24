# QueryCraft AI

QueryCraft AI turns natural-language questions into MySQL queries and runs them in a live database sandbox. Ask a question in the web app, review the generated SQL and its explanation, and see the query results.

## Key features

- **SELECT-only SQL security guard** checks generated statements before execution and blocks write operations, multiple statements, comments, and locking queries.
- **Live MySQL execution** runs accepted read-only queries against the sample database and displays the results.
- **Gemini AI explanations** provide a beginner-friendly explanation and identify the SQL concepts used.
- **Schema-aware generation** supplies the `departments` and `employees` table structure to Gemini.

## Tech stack

- Python and FastAPI
- React.js and Vite
- Tailwind CSS
- MySQL with PyMySQL
- Google Gemini API

## Local setup

### Prerequisites

Install Python 3, Node.js with npm, and MySQL Server. You will also need a Google Gemini API key.

### 1. Set up the database

Start MySQL, then open `backend/schema.sql` in MySQL Workbench, connect to your local server, and run the entire script. It creates the `querycraft_db` database and adds the sample `departments` and `employees` tables and rows.

### 2. Configure and run the backend

From the project root, create `backend/.env` with your local MySQL credentials and Gemini API key:

```dotenv
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_NAME=querycraft_db
DB_SSL=false
# Optional path to CA certificate if your hosted MySQL requires it:
# DB_SSL_CA=/path/to/ca.pem
# Comma-separated frontend origins allowed by CORS (defaults to *):
# ALLOWED_ORIGINS=http://localhost:5173,https://query-craft-ai-tan.vercel.app
GEMINI_API_KEY=your_gemini_api_key
```

In PowerShell, create and activate a virtual environment, install the dependencies, and start the API:

```powershell
cd backend
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8001
```

The API will be available at `http://127.0.0.1:8001`. Keep this terminal running. If PowerShell blocks activation, allow scripts for the current process with `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate the environment again.

### 3. Install and run the frontend

Open a second terminal at the project root and run:

```powershell
cd \\frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal (typically `http://localhost:5173`). The frontend connects to the backend at `http://127.0.0.1:8001` (or the URL set in `VITE_API_URL`).

## Deployment (Render + Vercel)

- **Backend (Render)**: Do **not** leave `DB_HOST=localhost` in production—Render containers do not run a local MySQL server. Provision a hosted MySQL database (e.g., Aiven, TiDB Cloud, or Railway), run `backend/schema.sql` against it, and set `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `DB_SSL` (`true` if required), `ALLOWED_ORIGINS`, and `GEMINI_API_KEY` in Render's Environment settings.
- **Frontend (Vercel)**: Set `VITE_API_URL` to your deployed backend URL (without a trailing slash).

## Project structure

```text
backend/
  main.py
  requirements.txt
  schema.sql
frontend/
  src/
  package.json
```
