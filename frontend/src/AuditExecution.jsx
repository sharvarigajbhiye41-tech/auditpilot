import { useState } from 'react'
import {
  Activity, AlertTriangle, CheckCircle2, Clock3, Download,
  FileText, Play, RefreshCw, ShieldAlert, Sparkles
} from 'lucide-react'

const money = (value) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(Number(value || 0))

const number = (value) => Number(value || 0).toLocaleString('en-IN')

const riskLevels = ['Critical', 'High', 'Medium', 'Low']

function AuditExecution() {
  const [invokeAgents, setInvokeAgents] = useState(true)
  const [generateReports, setGenerateReports] = useState(false)
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [expandedFinding, setExpandedFinding] = useState(null)
  const [showChecks, setShowChecks] = useState(false)

  async function runAudit() {
    setRunning(true)
    setError('')
    setResult(null)
    setExpandedFinding(null)

    try {
      const response = await fetch('/api/audit/run', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          invoke_agents: invokeAgents,
          generate_reports: generateReports,
        }),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || `Audit failed (${response.status})`)
      }

      setResult(data)
    } catch (err) {
      setError(err.message || 'Unable to execute audit.')
    } finally {
      setRunning(false)
    }
  }

  const classification = result?.classification || {}
  const riskCounts = classification.risk_counts || {}
  const findings = classification.findings || []
  const checks = result?.checks || {}
  const agent = result?.agent_workflow || {}
  const reports = result?.generated_reports || {}

  function reportUrl(filename, format) {
    const reportId = String(filename).replace(/\.[^.]+$/, '')
    return `/api/reports/${encodeURIComponent(reportId)}/download?format=${encodeURIComponent(format)}`
  }

  function formatCheckName(name) {
    return name
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (letter) => letter.toUpperCase())
  }

  function getCheckStatus(check) {
    if (!check || typeof check !== 'object') return 'UNKNOWN'
    return check.status || check.stats?.status || check.result || 'COMPLETED'
  }

  return (
    <div className="execution-page">
      <div className="execution-intro">
        <div>
          <h2>Audit execution centre</h2>
          <p>
            Run deterministic audit checks, classify financial risks and
            optionally invoke AI agents and generate reports.
          </p>
        </div>
        <span className="execution-live-badge">
          <span /> BACKEND CONNECTED
        </span>
      </div>

      <section className="panel execution-config">
        <div className="execution-config-heading">
          <div>
            <h3>Execution configuration</h3>
            <p>Choose which optional operations to include.</p>
          </div>
          <Activity size={23} />
        </div>

        <div className="execution-options">
          <label className="execution-option">
            <div>
              <Sparkles size={19} />
              <span>
                <strong>Invoke AI agents</strong>
                <small>Generate an AI-powered audit summary.</small>
              </span>
            </div>
            <input
              type="checkbox"
              checked={invokeAgents}
              onChange={(e) => setInvokeAgents(e.target.checked)}
              disabled={running}
            />
          </label>

          <label className="execution-option">
            <div>
              <FileText size={19} />
              <span>
                <strong>Generate reports</strong>
                <small>Export PDF, HTML and JSON reports.</small>
              </span>
            </div>
            <input
              type="checkbox"
              checked={generateReports}
              onChange={(e) => setGenerateReports(e.target.checked)}
              disabled={running}
            />
          </label>
        </div>

        <button
          className="run-audit-button"
          onClick={runAudit}
          disabled={running}
        >
          {running ? (
            <>
              <RefreshCw size={18} className="spin" />
              Executing audit...
            </>
          ) : (
            <>
              <Play size={18} />
              Run full audit
            </>
          )}
        </button>

        <p className="execution-note">
          The audit runs the backend's 12 deterministic checks and risk
          classification. Optional AI and report generation depend on your
          selections.
        </p>
      </section>

      {error && (
        <div className="error-banner">
          <AlertTriangle size={19} />
          <div>
            <strong>Audit execution failed</strong>
            <span>{error}</span>
          </div>
        </div>
      )}

      {running && (
        <section className="panel execution-running">
          <RefreshCw size={25} className="spin" />
          <div>
            <strong>Audit is running</strong>
            <p>
              Waiting for the backend to complete the audit pipeline.
              Please keep this page open.
            </p>
          </div>
        </section>
      )}

      {!result && !running && !error && (
        <section className="panel execution-empty">
          <ShieldAlert size={38} />
          <h3>Ready to execute audit</h3>
          <p>
            Select your execution options and click Run full audit to
            retrieve live results from the backend.
          </p>
        </section>
      )}

      {result && (
        <>
          <section className="execution-result-banner">
            <div>
              <span className="execution-result-label">EXECUTION STATUS</span>
              <h3>
                <CheckCircle2 size={21} />
                {result.status || 'COMPLETED'}
              </h3>
              <p>
                Overall risk status: {classification.overall_status || 'Not available'}
              </p>
            </div>
            <button
              className="secondary-button"
              onClick={runAudit}
              disabled={running}
            >
              <RefreshCw size={16} />
              Run again
            </button>
          </section>

          <div className="execution-summary-grid">
            <article className="execution-stat-card">
              <span>Total transactions</span>
              <strong>{number(classification.ledger_row_count)}</strong>
              <small>Ledger records analysed</small>
            </article>

            <article className="execution-stat-card">
              <span>Confirmed violations</span>
              <strong>{number(classification.confirmed_violation_count)}</strong>
              <small>Confirmed control violations</small>
            </article>

            <article className="execution-stat-card">
              <span>Potential risks</span>
              <strong>{number(classification.potential_risk_count)}</strong>
              <small>Require further investigation</small>
            </article>

            <article className="execution-stat-card">
              <span>Policy rules</span>
              <strong>{number(classification.policy_rule_count)}</strong>
              <small>Rules considered</small>
            </article>
          </div>

          <section className="panel execution-risk-panel">
            <div className="panel-heading">
              <div>
                <h3>Risk classification</h3>
                <p>Findings grouped by their classified risk level.</p>
              </div>
            </div>

            <div className="execution-risk-grid">
              {riskLevels.map((level) => (
                <div className={`execution-risk-card ${level.toLowerCase()}`} key={level}>
                  <span>{level}</span>
                  <strong>{number(riskCounts[level])}</strong>
                  <small>Findings</small>
                </div>
              ))}
            </div>
          </section>

          <section className="panel execution-steps-panel">
            <div className="panel-heading">
              <div>
                <h3>Execution pipeline</h3>
                <p>Steps returned by the audit backend.</p>
              </div>
            </div>

            <div className="execution-steps">
              {(result.steps || []).map((step, index) => (
                <div className="execution-step" key={`${step.name}-${index}`}>
                  <div className="execution-step-icon">
                    <CheckCircle2 size={18} />
                  </div>
                  <div>
                    <strong>{step.name}</strong>
                    <small>{step.status}</small>
                  </div>
                  <span className={`execution-step-status ${String(step.status).toLowerCase()}`}>
                    {step.status}
                  </span>
                </div>
              ))}
            </div>
          </section>

          <section className="panel execution-findings-panel">
            <div className="panel-heading">
              <div>
                <h3>Classified audit findings</h3>
                <p>{findings.length} findings returned by risk classification.</p>
              </div>
              <span className="panel-badge">AUDIT EVIDENCE</span>
            </div>

            {findings.length === 0 ? (
              <div className="vendor-empty">No findings returned.</div>
            ) : (
              <div className="execution-findings-list">
                {findings.map((finding) => {
                  const id = finding.finding_id
                  const evidence = finding.supporting_evidence || {}
                  const expanded = expandedFinding === id

                  return (
                    <article className="execution-finding" key={id}>
                      <button
                        className="execution-finding-header"
                        onClick={() => setExpandedFinding(expanded ? null : id)}
                      >
                        <div className="execution-finding-main">
                          <span className={`severity-badge ${(finding.risk_level || 'low').toLowerCase()}`}>
                            {finding.risk_level || 'Unclassified'}
                          </span>
                          <strong>{finding.title || id}</strong>
                          <small>{finding.determination || 'No determination'}</small>
                        </div>
                        <div className="execution-finding-metrics">
                          <span>{number(evidence.flagged_count)} flagged</span>
                          <strong>{money(evidence.financial_exposure)}</strong>
                        </div>
                      </button>

                      {expanded && (
                        <div className="execution-finding-details">
                          <h4>Classification reason</h4>
                          <p>{finding.classification_reason || 'Not provided.'}</p>

                          <h4>What happened</h4>
                          <p>{finding.what_happened || 'Not provided.'}</p>

                          <h4>Why flagged</h4>
                          <p>{finding.why_flagged || 'Not provided.'}</p>

                          <h4>Applicable policy</h4>
                          <p>{finding.applicable_policy_rule || 'Not provided.'}</p>

                          <h4>Sample transaction IDs</h4>
                          <p>
                            {(evidence.sample_ids || []).join(', ') || 'No sample IDs available.'}
                          </p>

                          <h4>Next investigation steps</h4>
                          <ul>
                            {(finding.next_investigation_steps || []).map((item, index) => (
                              <li key={index}>{item}</li>
                            ))}
                          </ul>

                          <h4>Recommended actions</h4>
                          <ul>
                            {(finding.recommended_actions || []).map((item, index) => (
                              <li key={index}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </article>
                  )
                })}
              </div>
            )}
          </section>

          <section className="panel execution-checks-panel">
            <button
              className="execution-checks-toggle"
              onClick={() => setShowChecks(!showChecks)}
            >
              <div>
                <h3>Deterministic audit checks</h3>
                <p>{Object.keys(checks).length} check results returned by backend.</p>
              </div>
              <span>{showChecks ? 'Hide checks' : 'View checks'}</span>
            </button>

            {showChecks && (
              <div className="execution-checks-list">
                {Object.entries(checks).map(([name, check]) => (
                  <details className="execution-check" key={name}>
                    <summary>
                      <strong>{formatCheckName(name)}</strong>
                      <span>{getCheckStatus(check)}</span>
                    </summary>
                    <pre>{JSON.stringify(check, null, 2)}</pre>
                  </details>
                ))}
              </div>
            )}
          </section>

          <section className="execution-bottom-grid">
            <article className="panel execution-agent-panel">
              <div className="panel-heading">
                <div>
                  <h3>AI agent workflow</h3>
                  <p>Optional multi-agent audit analysis.</p>
                </div>
                <Sparkles size={21} />
              </div>
              <span className={`execution-agent-status ${String(agent.status).toLowerCase()}`}>
                {agent.status || 'UNKNOWN'}
              </span>
              <p>{agent.narrative || 'No agent narrative returned.'}</p>
              <small>
                {agent.invoked ? 'AI agents were requested.' : 'AI agent workflow was skipped.'}
              </small>
            </article>

            <article className="panel execution-reports-panel">
              <div className="panel-heading">
                <div>
                  <h3>Generated reports</h3>
                  <p>Download reports generated during this execution.</p>
                </div>
                <FileText size={21} />
              </div>

              {Object.keys(reports).length === 0 ? (
                <p className="execution-no-reports">
                  No reports generated in this execution.
                  Enable Generate reports before running the audit.
                </p>
              ) : (
                <div className="execution-report-list">
                  {Object.entries(reports).map(([format, filename]) => (
                    <a
                      className="execution-report-link"
                      href={reportUrl(filename, format)}
                      key={format}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <FileText size={17} />
                      <span>
                        <strong>{format.toUpperCase()} report</strong>
                        <small>{filename}</small>
                      </span>
                      <Download size={17} />
                    </a>
                  ))}
                </div>
              )}
            </article>
          </section>
        </>
      )}
    </div>
  )
}

export default AuditExecution
