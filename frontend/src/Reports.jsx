import { useEffect, useState } from 'react'
import {
  FileText, Download, RefreshCw, AlertTriangle,
  FileJson, FileCode, File
} from 'lucide-react'

const formats = [
  { name: 'pdf', label: 'PDF', icon: File },
  { name: 'html', label: 'HTML', icon: FileCode },
  { name: 'json', label: 'JSON', icon: FileJson },
]

export default function Reports() {
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [includeAI, setIncludeAI] = useState(true)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  async function loadReports() {
    setLoading(true)
    setError('')

    try {
      const response = await fetch('/api/reports')
      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || 'Unable to load reports')
      }

      setReports(data.reports || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function generateReports() {
    setGenerating(true)
    setError('')
    setMessage('')

    try {
      const response = await fetch('/api/reports/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ include_ai_analysis: includeAI }),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || 'Report generation failed')
      }

      setMessage(`Report generated successfully: ${data.report_id}`)
      await loadReports()
    } catch (err) {
      setError(err.message)
    } finally {
      setGenerating(false)
    }
  }

  function getReportId(report) {
    return report.report_id || report.id || report.filename?.replace(/\.(pdf|html|json)$/i, '')
  }

  function getDownloadUrl(report, format) {
    const id = getReportId(report)
    return `/api/reports/${encodeURIComponent(id)}/download?format=${format}`
  }

  useEffect(() => {
    // Load the report list when the page is first opened.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadReports()
  }, [])

  return (
    <div className="reports-page">
      <div className="reports-heading">
        <div>
          <h2>Audit Reports</h2>
          <p>Generate, manage and download your financial audit reports.</p>
        </div>
        <button
          className="reports-generate-button"
          onClick={generateReports}
          disabled={generating}
        >
          <FileText size={18} />
          {generating ? 'Generating...' : 'Generate Reports'}
        </button>
      </div>

      <section className="panel reports-config">
        <div>
          <h3>Report configuration</h3>
          <p>Choose whether to include AI-generated analysis.</p>
        </div>
        <label>
          <input
            type="checkbox"
            checked={includeAI}
            onChange={(event) => setIncludeAI(event.target.checked)}
            disabled={generating}
          />
          Include AI analysis
        </label>
      </section>

      {error && (
        <div className="error-banner">
          <AlertTriangle size={18} />
          {error}
        </div>
      )}

      {message && (
        <div className="reports-success">
          {message}
        </div>
      )}

      <section className="panel reports-panel">
        <div className="reports-panel-heading">
          <div>
            <h3>Generated reports</h3>
            <p>{reports.length} report records available</p>
          </div>
          <button onClick={loadReports} disabled={loading}>
            <RefreshCw size={16} />
            Refresh
          </button>
        </div>

        {loading ? (
          <p>Loading reports...</p>
        ) : reports.length === 0 ? (
          <div className="reports-empty">
            <FileText size={40} />
            <h3>No reports found</h3>
            <p>Generate your first audit report.</p>
          </div>
        ) : (
          <div className="reports-list">
            {reports.map((report, index) => {
              const id = getReportId(report)

              return (
                <article className="reports-item" key={id || index}>
                  <div className="reports-item-icon">
                    <FileText size={23} />
                  </div>

                  <div className="reports-item-info">
                    <strong>{id || `Audit Report ${index + 1}`}</strong>
                    <small>
                      {report.created_at || report.date || report.filename || 'Audit report'}
                    </small>
                  </div>

                  <div className="reports-download-options">
                    {formats.map(({ name, label, icon: Icon }) => (
                      <a
                        key={name}
                        href={getDownloadUrl(report, name)}
                        className="reports-download"
                        target="_blank"
                        rel="noreferrer"
                      >
                        <Icon size={15} />
                        {label}
                        <Download size={14} />
                      </a>
                    ))}
                  </div>
                </article>
              )
            })}
          </div>
        )}
      </section>
    </div>
  )
}
