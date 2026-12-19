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
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_NAME=querycraft_db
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
cd frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal (typically `http://localhost:5173`). The frontend connects to the backend at `http://127.0.0.1:8001`.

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
