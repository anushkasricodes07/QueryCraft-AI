import { useEffect, useState } from 'react'
import './App.css'

const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8001').replace(/\/+$/, '')

const sampleQuestions = [
  'Show all employees in Engineering',
  'Find the top 3 highest paid employees',
  'Count employees in each department',
]

function Icon({ name, size = 18 }) {
  const paths = {
    database: (
      <>
        <ellipse cx="12" cy="5" rx="8" ry="3" />
        <path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5" />
        <path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />
      </>
    ),
    sparkles: (
      <>
        <path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-2-5.8L4 11l6-2.2L12 3Z" />
        <path d="m19 14 1.1 2.9L23 18l-2.9 1.1L19 22l-1.1-2.9L15 18l2.9-1.1L19 14Z" />
      </>
    ),
    copy: (
      <>
        <rect x="8" y="8" width="12" height="12" rx="2" />
        <path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3" />
      </>
    ),
    play: <path d="m8 5 12 7-12 7V5Z" />,
    table: (
      <>
        <rect x="3" y="4" width="18" height="16" rx="2" />
        <path d="M3 10h18M9 4v16m6-10v10" />
      </>
    ),
    refresh: (
      <>
        <path d="M20 7v5h-5M4 17v-5h5" />
        <path d="M5.6 9a7 7 0 0 1 11.6-2L20 12M4 12l2.8 5a7 7 0 0 0 11.6-2" />
      </>
    ),
  }

  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  )
}

function getErrorMessage(errorData, status) {
  if (typeof errorData?.detail === 'string') return errorData.detail
  if (Array.isArray(errorData?.detail) && errorData.detail.length > 0) {
    const messages = errorData.detail
      .map((item) => (typeof item?.msg === 'string' ? item.msg : null))
      .filter(Boolean)
    if (messages.length > 0) return messages.join(' ')
  }
  return `Request failed (${status}). Check that the backend is running and try again.`
}

async function readJsonResponse(response) {
  const rawText = await response.text()
  if (!rawText) return null
  try {
    return JSON.parse(rawText)
  } catch {
    return null
  }
}

function getNetworkErrorMessage(error, fallbackMessage) {
  if (error?.name === 'TypeError' && /fetch|network/i.test(error.message || '')) {
    return 'Unable to reach the backend API. It may be starting up or offline—please try again in a moment.'
  }
  return error?.message || fallbackMessage
}

function formatCell(value) {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function App() {
  const [schema, setSchema] = useState(null)
  const [schemaError, setSchemaError] = useState('')
  const [schemaLoading, setSchemaLoading] = useState(true)
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState(null)
  const [queryError, setQueryError] = useState('')
  const [isRunning, setIsRunning] = useState(false)
  const [copyMessage, setCopyMessage] = useState('')

  async function fetchSchema() {
    const controller = new AbortController()
    const timeoutId = window.setTimeout(() => controller.abort(), 45000)
    try {
      const response = await fetch(`${API_BASE_URL}/api/schema`, { signal: controller.signal })
      const data = await readJsonResponse(response)
      if (!response.ok) throw new Error(getErrorMessage(data, response.status))
      if (!data?.tables || typeof data.tables !== 'object') {
        throw new Error('The backend returned an unexpected schema response.')
      }
      return data.tables
    } catch (error) {
      if (error.name === 'AbortError') {
        throw new Error('Loading the schema timed out. Confirm the backend and database are responding.')
      }
      throw error
    } finally {
      window.clearTimeout(timeoutId)
    }
  }

  async function loadSchema() {
    setSchemaLoading(true)
    setSchemaError('')
    try {
      setSchema(await fetchSchema())
    } catch (error) {
      setSchemaError(getNetworkErrorMessage(error, 'Could not load the database schema.'))
    } finally {
      setSchemaLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    fetchSchema()
      .then((tables) => {
        if (active) setSchema(tables)
      })
      .catch((error) => {
        if (active) setSchemaError(getNetworkErrorMessage(error, 'Could not load the database schema.'))
      })
      .finally(() => {
        if (active) setSchemaLoading(false)
      })
    return () => { active = false }
  }, [])

  async function runQuery(questionToRun = question) {
    const trimmedQuestion = questionToRun.trim()
    if (!trimmedQuestion || isRunning) return

    setQuestion(trimmedQuestion)
    setIsRunning(true)
    setQueryError('')
    setCopyMessage('')
    const controller = new AbortController()
    const timeoutId = window.setTimeout(() => controller.abort(), 60000)
    try {
      const response = await fetch(`${API_BASE_URL}/api/generate-sql`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: trimmedQuestion }),
        signal: controller.signal,
      })
      const data = await readJsonResponse(response)
      if (!response.ok) throw new Error(getErrorMessage(data, response.status))
      if (!data || typeof data.sqlQuery !== 'string') {
        throw new Error('The backend returned an unexpected query response.')
      }
      setResult({
        ...data,
        results: Array.isArray(data.results) ? data.results : [],
        conceptsUsed: Array.isArray(data.conceptsUsed) ? data.conceptsUsed : [],
      })
    } catch (error) {
      setResult(null)
      setQueryError(error.name === 'AbortError'
        ? 'The query request timed out. Check the backend and try again.'
        : getNetworkErrorMessage(error, 'Could not generate or run the SQL query.'))
    } finally {
      window.clearTimeout(timeoutId)
      setIsRunning(false)
    }
  }

  async function copySql() {
    try {
      await navigator.clipboard.writeText(result.sqlQuery)
      setCopyMessage('Copied')
    } catch {
      setCopyMessage('Copy unavailable')
    }
    window.setTimeout(() => setCopyMessage(''), 1800)
  }

  const connectionState = schemaLoading
    ? 'loading'
    : schemaError
      ? 'error'
      : schema
        ? 'connected'
        : 'error'
  const connectionLabel = schemaLoading
    ? 'Connecting…'
    : schemaError
      ? 'Database offline'
      : 'MySQL connected'

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="QueryCraft AI home">
          <span className="brand-mark"><Icon name="database" size={21} /></span>
          <span className="brand-name">QueryCraft <span>AI</span></span>
        </a>
        <div className="topbar-status"><span className={`status-dot ${connectionState}`} /> SQL sandbox</div>
      </header>

      <main className="page-content">
        <section className="page-heading">
          <div>
            <p className="eyebrow">YOUR DATABASE, IN PLAIN ENGLISH</p>
            <h1>QueryCraft AI <span>– Natural Language to SQL Sandbox</span></h1>
            <p className="page-subtitle">Ask a question. Get a query, live results, and a clear explanation.</p>
          </div>
          <div className={`connection-pill ${connectionState}`}><span className={`status-dot ${connectionState}`} /> {connectionLabel}</div>
        </section>

        <div className="workspace">
          <aside className="sidebar">
            <section className="panel schema-panel">
              <div className="panel-heading">
                <div className="heading-icon blue"><Icon name="database" /></div>
                <div>
                  <h2>Database schema</h2>
                  <p>Tables available to query</p>
                </div>
                <button className="icon-button schema-refresh" type="button" onClick={loadSchema} aria-label="Refresh schema" disabled={schemaLoading}>
                  <Icon name="refresh" size={16} />
                </button>
              </div>

              {schemaLoading && <div className="schema-message">Loading schema…</div>}
              {schemaError && (
                <div className="schema-error">
                  <p>{schemaError}</p>
                  <button type="button" className="text-button" onClick={loadSchema}>Try again</button>
                </div>
              )}
              {schema && Object.entries(schema).map(([tableName, columns]) => (
                <div className="schema-table" key={tableName}>
                  <div className="schema-table-name"><Icon name="table" size={15} /> {tableName}</div>
                  <ul>
                    {columns.map((column) => (
                      <li key={column.name}>
                        <span className="column-name">{column.name}</span>
                        <span className="column-type">{column.type}</span>
                        {column.key === 'PRI' && <span className="key-badge">PK</span>}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </section>

            <section className="tip-card">
              <div className="tip-icon"><Icon name="sparkles" size={17} /></div>
              <div>
                <h3>Try asking naturally</h3>
                <p>No SQL knowledge needed. QueryCraft translates your question and explains the result.</p>
              </div>
            </section>
          </aside>

          <div className="main-column">
            <section className="panel query-panel">
              <div className="panel-heading query-heading">
                <div className="heading-icon violet"><Icon name="sparkles" /></div>
                <div>
                  <h2>Ask your database</h2>
                  <p>Describe the data you want to explore</p>
                </div>
              </div>

              <form className="query-form" onSubmit={(event) => { event.preventDefault(); runQuery() }}>
                <label className="sr-only" htmlFor="question">Your question</label>
                <textarea
                  id="question"
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                      event.preventDefault()
                      runQuery()
                    }
                  }}
                  placeholder="e.g. Which employees earn more than 800,000?"
                  rows={3}
                  maxLength={2000}
                />
                <div className="query-form-footer">
                  <span className="input-hint">Be specific for the most useful results.</span>
                  <button className="run-button" type="submit" disabled={!question.trim() || isRunning}>
                    {isRunning ? <span className="spinner" /> : <Icon name="play" size={16} />}
                    {isRunning ? 'Generating…' : 'Generate & Run SQL'}
                  </button>
                </div>
              </form>

              <div className="sample-questions">
                <span className="samples-label">QUICK START</span>
                <div className="sample-chips">
                  {sampleQuestions.map((sample) => (
                    <button
                      className="sample-chip"
                      key={sample}
                      type="button"
                      onClick={() => runQuery(sample)}
                      disabled={isRunning}
                    >
                      {sample}
                    </button>
                  ))}
                </div>
              </div>
              {queryError && <div className="query-error" role="alert">{queryError}</div>}
            </section>

            <section className="panel result-panel sql-panel">
              <div className="result-heading">
                <div className="result-title">
                  <span className="result-number">01</span>
                  <div><h2>Generated SQL Query</h2><p>The query generated for your question</p></div>
                </div>
                {result && (
                  <button className="copy-button" type="button" onClick={copySql}>
                    <Icon name="copy" size={15} /> {copyMessage || 'Copy SQL'}
                  </button>
                )}
              </div>
              <div className={`sql-code ${result ? '' : 'empty-state'}`}>
                {result ? <pre><code>{result.sqlQuery}</code></pre> : <p>Your generated SQL will appear here.</p>}
              </div>
            </section>

            <section className="panel result-panel">
              <div className="result-heading">
                <div className="result-title">
                  <span className="result-number">02</span>
                  <div><h2>Live Database Results</h2><p>Rows returned from your database</p></div>
                </div>
                {result && <span className="row-count">{result.results.length} {result.results.length === 1 ? 'row' : 'rows'}</span>}
              </div>
              {result ? (
                result.results.length > 0 ? (
                  <div className="results-table-wrap">
                    <table className="results-table">
                      <thead><tr>{Object.keys(result.results[0]).map((column) => <th key={column}>{column.replaceAll('_', ' ')}</th>)}</tr></thead>
                      <tbody>
                        {result.results.map((row, rowIndex) => (
                          <tr key={rowIndex}>
                            {Object.values(row).map((value, cellIndex) => <td key={cellIndex}>{formatCell(value)}</td>)}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : <div className="empty-results">The query ran successfully but returned no rows.</div>
              ) : <div className="results-placeholder"><Icon name="table" size={19} /><span>Run a question to see your results here.</span></div>}
            </section>

            <section className="panel result-panel explanation-panel">
              <div className="result-heading">
                <div className="result-title">
                  <span className="result-number">03</span>
                  <div><h2>AI Explanation &amp; SQL Concepts</h2><p>Understand how your query works</p></div>
                </div>
              </div>
              {result ? (
                <div className="explanation-content">
                  <p>{result.explanation}</p>
                  {result.conceptsUsed.length > 0 && (
                    <div className="concepts">
                      <span className="concepts-label">CONCEPTS</span>
                      {result.conceptsUsed.map((concept, index) => <span className="concept-badge" key={`${concept}-${index}`}>{concept}</span>)}
                    </div>
                  )}
                </div>
              ) : <div className="explanation-placeholder">Your query explanation and SQL concepts will show up here.</div>}
            </section>
          </div>
        </div>
        <footer className="page-footer">QueryCraft AI <span>·</span> Read-only queries, real-time insights.</footer>
      </main>
    </div>
  )
}

export default App
