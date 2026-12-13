import { Upload as UploadIcon } from 'lucide-react'
import { Settings as SettingsIcon } from 'lucide-react'
import Reports from './Reports'
import DataUpload from './DataUpload'
import Assistant from './Assistant'
import Settings from './Settings'
import { useCallback, useEffect, useState } from 'react'
import {
  Activity, AlertTriangle, ArrowUpRight, BarChart3, Bell, Bot,
  CheckCircle2, ChevronDown, CircleDollarSign, Clock3, FileText,
  LayoutDashboard, LoaderCircle, Menu, RefreshCw, Search, Shield,
  ShieldAlert, ShieldCheck, Users, X
} from 'lucide-react'
import {
  Area, AreaChart, CartesianGrid, Cell, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis
} from 'recharts'
import './App.css'
import VendorRisks from './VendorRisks'
import AuditExecution from './AuditExecution'

const API = '/api'

const navigation = [
  { label: 'Overview', icon: LayoutDashboard },
  { label: 'Fraud Detection', icon: ShieldAlert },
  { label: 'Vendor Risks', icon: Users },
  { label: 'Audit Execution', icon: Activity },
  { label: 'AI Assistant', icon: Bot },
  { label: 'Reports', icon: FileText },
  { label: 'Settings', icon: SettingsIcon },
  { label: 'Data Upload', icon: UploadIcon },
]

const money = (value) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(Number(value || 0))

const number = (value) => Number(value || 0).toLocaleString('en-IN')

function App() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)
  const [notice, setNotice] = useState('')
  const [active, setActive] = useState('Overview')
  const [mobileOpen, setMobileOpen] = useState(false)

  const [fraudData, setFraudData] = useState(null)
  const [fraudLoading, setFraudLoading] = useState(false)
  const [fraudError, setFraudError] = useState('')
  const [searchTerm, setSearchTerm] = useState('')
  const [severityFilter, setSeverityFilter] = useState('All')
  const [selectedCategory, setSelectedCategory] = useState('All')

  const fetchDashboard = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const response = await fetch(`${API}/dashboard`)
      if (!response.ok) throw new Error(`Dashboard request failed (${response.status})`)
      setData(await response.json())
    } catch (err) {
      setError(err.message || 'Could not connect to AuditPilot API.')
    } finally {
      setLoading(false)
    }
  }, [])

  const fetchFraud = useCallback(async () => {
    setFraudLoading(true)
    setFraudError('')
    try {
      const response = await fetch(`${API}/audit/findings`)
      if (!response.ok) throw new Error(`Fraud findings request failed (${response.status})`)
      setFraudData(await response.json())
    } catch (err) {
      setFraudError(err.message || 'Could not load fraud findings.')
    } finally {
      setFraudLoading(false)
    }
  }, [])

  useEffect(() => {
    // This effect intentionally starts the initial asynchronous dashboard request.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    fetchDashboard()
  }, [fetchDashboard])

  useEffect(() => {
    if (active === 'Fraud Detection' && !fraudData) {
      // This effect intentionally starts the fraud findings request on first visit.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      fetchFraud()
    }
  }, [active, fraudData, fetchFraud])

  async function runAudit() {
    setRunning(true)
    setNotice('')
    try {
      const response = await fetch(`${API}/audit/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          invoke_agents: false,
          generate_reports: false,
        }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.detail || 'Audit execution failed.')
      setNotice(
        `Audit completed successfully. Status: ${
          result.classification?.overall_status || result.status
        }`
      )
      await fetchDashboard()
      setFraudData(null)
    } catch (err) {
      setNotice(err.message || 'Unable to run audit.')
    } finally {
      setRunning(false)
    }
  }

  const kpis = data?.kpis || {}
  const riskData = (data?.risk_distribution || []).filter((item) => item.value > 0)

  const revenueData = (data?.monthly_revenue || []).map((item) => ({
    ...item,
    month: item.date,
  }))

  const activity = data?.recent_activity || []
  const exposure = data?.exposure_breakdown || []

  const cards = [
    {
      label: 'Transactions Analyzed',
      value: number(kpis.total_transactions_analyzed),
      icon: BarChart3,
      tone: 'blue',
      note: 'Across uploaded ledger data',
    },
    {
      label: 'Fraud Findings',
      value: number(kpis.fraud_findings_count),
      icon: ShieldAlert,
      tone: 'red',
      note: 'Flagged transaction records',
    },
    {
      label: 'Verified Exposure',
      value: money(kpis.total_verified_exposure),
      icon: CircleDollarSign,
      tone: 'purple',
      note: 'Deduplicated transaction exposure',
    },
    {
      label: 'Vendor Risks',
      value: number(kpis.vendor_risk_count),
      icon: Users,
      tone: 'amber',
      note: 'Vendors requiring review',
    },
  ]

  const categories = fraudData?.categories || []
  const transactions = fraudData?.transactions || []

  const filteredTransactions = transactions.filter((item) => {
    const search = searchTerm.toLowerCase()

    const matchesSearch =
      !search ||
      [
        item.transaction_id,
        item.vendor_id,
        item.employee_id,
        item.approved_by,
        item.description,
        ...(item.category_labels || []),
      ].some((value) => String(value || '').toLowerCase().includes(search))

    const matchesSeverity =
      severityFilter === 'All' || item.severity === severityFilter

    const matchesCategory =
      selectedCategory === 'All' ||
      (item.categories || []).includes(selectedCategory)

    return matchesSearch && matchesSeverity && matchesCategory
  })

  const totalExposure = categories.reduce(
    (sum, item) => sum + Number(item.exposure || 0),
    0
  )

  function renderOverview() {
    return (
      <>
        <section className="section-heading">
          <div>
            <h2>Performance snapshot</h2>
            <p>Live metrics from your audit engine</p>
          </div>
          <span className="live-label">
            <span className="status-dot" /> LIVE DATA
          </span>
        </section>

        <section className="kpi-grid">
          {cards.map(({ label, value, icon: Icon, tone, note }) => (
            <article className="kpi-card" key={label}>
              <div className="kpi-top">
                <span>{label}</span>
                <div className={`kpi-icon ${tone}`}>
                  <Icon size={19} />
                </div>
              </div>
              <div className="kpi-value">{loading ? '—' : value}</div>
              <div className="kpi-note">{note}</div>
            </article>
          ))}
        </section>

        <section className="chart-grid">
          <article className="panel risk-panel">
            <div className="panel-heading">
              <div>
                <h3>Risk distribution</h3>
                <p>Findings grouped by severity</p>
              </div>
              <span className="panel-badge">CURRENT</span>
            </div>

            {riskData.length ? (
              <div className="risk-chart-wrap">
                <div className="donut-wrap">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={riskData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius="68%"
                        outerRadius="90%"
                        paddingAngle={4}
                        stroke="none"
                      >
                        {riskData.map((entry) => (
                          <Cell
                            key={entry.name}
                            fill={{
                              Critical: '#f05252',
                              High: '#f59e0b',
                              Medium: '#4388ed',
                              Low: '#24b47e',
                            }[entry.name] || '#718096'}
                          />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>

                  <div className="donut-center">
                    <strong>
                      {number(
                        riskData.reduce((sum, item) => sum + item.value, 0)
                      )}
                    </strong>
                    <span>Total risks</span>
                  </div>
                </div>

                <div className="risk-legend">
                  {['Critical', 'High', 'Medium', 'Low'].map((level) => {
                    const item = riskData.find((entry) => entry.name === level)
                    return (
                      <div className="legend-row" key={level}>
                        <span className={`legend-dot ${level.toLowerCase()}`} />
                        <span>{level}</span>
                        <strong>{number(item?.value)}</strong>
                      </div>
                    )
                  })}
                </div>
              </div>
            ) : (
              <div className="empty-chart">
                {loading ? 'Loading risk data...' : 'No risk data available.'}
              </div>
            )}
          </article>

          <article className="panel revenue-panel">
            <div className="panel-heading">
              <div>
                <h3>Monthly revenue trend</h3>
                <p>Revenue movement from financial records</p>
              </div>
              <span className="panel-badge">FINANCIALS</span>
            </div>

            {revenueData.length ? (
              <div className="revenue-chart">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart
                    data={revenueData}
                    margin={{ top: 12, right: 8, left: 4, bottom: 0 }}
                  >
                    <defs>
                      <linearGradient
                        id="revenueFill"
                        x1="0"
                        y1="0"
                        x2="0"
                        y2="1"
                      >
                        <stop
                          offset="0%"
                          stopColor="#3986f6"
                          stopOpacity={0.28}
                        />
                        <stop
                          offset="95%"
                          stopColor="#3986f6"
                          stopOpacity={0.01}
                        />
                      </linearGradient>
                    </defs>
                    <CartesianGrid
                      stroke="#263449"
                      strokeDasharray="4 5"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="month"
                      tick={{ fill: '#8290a5', fontSize: 11 }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <YAxis
                      tick={{ fill: '#8290a5', fontSize: 11 }}
                      axisLine={false}
                      tickLine={false}
                      tickFormatter={(v) => `₹${number(v)}`}
                      width={65}
                    />
                    <Tooltip
                      formatter={(v) => money(v)}
                      contentStyle={{
                        background: '#111d30',
                        border: '1px solid #263449',
                        borderRadius: 10,
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="revenue"
                      stroke="#4388ed"
                      strokeWidth={2.5}
                      fill="url(#revenueFill)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="empty-chart">No monthly revenue data available.</div>
            )}
          </article>
        </section>

        <section className="lower-grid">
          <article className="panel exposure-panel">
            <div className="panel-heading">
              <div>
                <h3>Exposure breakdown</h3>
                <p>Financial exposure by risk category</p>
              </div>
              <ArrowUpRight size={18} className="muted-icon" />
            </div>

            {exposure.length ? (
              exposure.slice(0, 6).map((item) => {
                const max = Math.max(
                  ...exposure.map((x) => Number(x.amount || 0)),
                  1
                )

                return (
                  <div className="exposure-item" key={item.category}>
                    <div className="exposure-label">
                      <span>{item.category}</span>
                      <strong>{money(item.amount)}</strong>
                    </div>
                    <div className="progress-track">
                      <div
                        className="progress-fill"
                        style={{
                          width: `${Math.max(
                            2,
                            (Number(item.amount) / max) * 100
                          )}%`,
                        }}
                      />
                    </div>
                  </div>
                )
              })
            ) : (
              <div className="empty-small">No exposure data available.</div>
            )}

            {kpis.trial_balance_gap > 0 && (
              <div className="gap-note">
                <AlertTriangle size={15} />
                Trial balance gap: {money(kpis.trial_balance_gap)}
              </div>
            )}
          </article>

          <article className="panel activity-panel">
            <div className="panel-heading">
              <div>
                <h3>Recent activity</h3>
                <p>Latest audit operations</p>
              </div>
              <Clock3 size={18} className="muted-icon" />
            </div>

            {activity.length ? (
              activity.slice(0, 5).map((item, index) => (
                <div
                  className="activity-item"
                  key={`${item.timestamp}-${index}`}
                >
                  <div
                    className={`activity-icon ${
                      item.status === 'WARNING' ? 'warning' : ''
                    }`}
                  >
                    {item.status === 'WARNING' ? (
                      <AlertTriangle size={16} />
                    ) : (
                      <CheckCircle2 size={16} />
                    )}
                  </div>
                  <div className="activity-copy">
                    <strong>{item.action}</strong>
                    <span>{item.detail}</span>
                  </div>
                  <span className="activity-time">
                    {item.timestamp
                      ? new Date(item.timestamp).toLocaleDateString()
                      : ''}
                  </span>
                </div>
              ))
            ) : (
              <div className="empty-small">No recent activity yet.</div>
            )}
          </article>
        </section>
      </>
    )
  }

  function renderFraudDetection() {
    return (
      <div className="fraud-page">
        <section className="fraud-summary">
          <article className="fraud-summary-card">
            <span>Total matching findings</span>
            <strong>{number(fraudData?.total_matching)}</strong>
            <small>Flagged transaction records</small>
          </article>

          <article className="fraud-summary-card">
            <span>Risk categories</span>
            <strong>{number(categories.length)}</strong>
            <small>Detected risk patterns</small>
          </article>

          <article className="fraud-summary-card critical-card">
            <span>Critical categories</span>
            <strong>
              {number(categories.filter((x) => x.severity === 'Critical').length)}
            </strong>
            <small>Require immediate review</small>
          </article>

          <article className="fraud-summary-card">
            <span>Category exposure</span>
            <strong>{money(totalExposure)}</strong>
            <small>Sum of category exposures</small>
          </article>
        </section>

        <section className="panel fraud-categories-panel">
          <div className="panel-heading">
            <div>
              <h3>Detected risk categories</h3>
              <p>Select a category to filter the transaction records</p>
            </div>
            <span className="panel-badge">RISK ANALYSIS</span>
          </div>

          {fraudLoading ? (
            <div className="empty-chart">Loading fraud categories...</div>
          ) : (
            <div className="fraud-category-grid">
              <button
                className={`fraud-category ${
                  selectedCategory === 'All' ? 'selected' : ''
                }`}
                onClick={() => setSelectedCategory('All')}
              >
                <span className="category-top">
                  <span>All findings</span>
                  <ShieldAlert size={17} />
                </span>
                <strong>{number(fraudData?.total_matching)}</strong>
                <small>All risk categories</small>
              </button>

              {categories.map((category) => (
                <button
                  key={category.id}
                  className={`fraud-category ${
                    selectedCategory === category.id ? 'selected' : ''
                  }`}
                  onClick={() => setSelectedCategory(category.id)}
                >
                  <span className="category-top">
                    <span>{category.label}</span>
                    <span
                      className={`severity-dot ${category.severity.toLowerCase()}`}
                    />
                  </span>
                  <strong>{number(category.count)}</strong>
                  <small>{money(category.exposure)} exposure</small>
                  <span
                    className={`severity-badge ${category.severity.toLowerCase()}`}
                  >
                    {category.severity}
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="panel transaction-panel">
          <div className="panel-heading">
            <div>
              <h3>Flagged transactions</h3>
              <p>Review suspicious transactions detected by AuditPilot</p>
            </div>
            <span className="panel-badge">
              {number(filteredTransactions.length)} RECORDS
            </span>
          </div>

          <div className="fraud-filters">
            <div className="fraud-search">
              <Search size={17} />
              <input
                type="text"
                placeholder="Search transaction, vendor or employee..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
            </div>

            <select
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              aria-label="Filter by severity"
            >
              <option value="All">All severities</option>
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>

            <button
              className="secondary-button"
              onClick={() => {
                setSearchTerm('')
                setSeverityFilter('All')
                setSelectedCategory('All')
              }}
            >
              Clear filters
            </button>
          </div>

          {fraudError && (
            <div className="error-banner fraud-error">
              <AlertTriangle size={18} />
              <span>{fraudError}</span>
              <button className="secondary-button" onClick={fetchFraud}>
                Retry
              </button>
            </div>
          )}

          {fraudLoading ? (
            <div className="empty-chart">
              <LoaderCircle className="spin" size={23} />
              Loading transactions...
            </div>
          ) : (
            <div className="table-scroll">
              <table className="fraud-table">
                <thead>
                  <tr>
                    <th>Transaction ID</th>
                    <th>Date</th>
                    <th>Vendor</th>
                    <th>Amount</th>
                    <th>Employee</th>
                    <th>Risk category</th>
                    <th>Severity</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredTransactions.map((item) => (
                    <tr key={item.transaction_id}>
                      <td className="transaction-id">
                        {item.transaction_id}
                      </td>
                      <td>{item.date}</td>
                      <td>{item.vendor_id}</td>
                      <td className="amount-cell">{money(item.amount)}</td>
                      <td>{item.employee_id || '—'}</td>
                      <td>
                        {(item.category_labels || []).join(', ') || '—'}
                      </td>
                      <td>
                        <span
                          className={`severity-badge ${String(
                            item.severity || 'Low'
                          ).toLowerCase()}`}
                        >
                          {item.severity || 'Low'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {!filteredTransactions.length && (
                <div className="empty-chart">
                  No matching transactions found.
                </div>
              )}
            </div>
          )}

          <div className="table-footer">
            Showing {number(filteredTransactions.length)} of{' '}
            {number(transactions.length)} returned transaction records.
            {fraudData?.total_matching > transactions.length && (
              <span>
                {' '}
                The API reports {number(fraudData.total_matching)} total
                matching findings.
              </span>
            )}
          </div>
        </section>
      </div>
    )
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileOpen ? 'sidebar-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark">
            <ShieldCheck size={23} />
          </div>
          <div>
            <div className="brand-name">AuditPilot</div>
            <div className="brand-subtitle">INTELLIGENCE PLATFORM</div>
          </div>
          <button
            className="mobile-close"
            onClick={() => setMobileOpen(false)}
            aria-label="Close menu"
          >
            <X size={20} />
          </button>
        </div>

        <div className="workspace-label">WORKSPACE</div>

        <nav className="nav-list">
          {navigation.map(({ label, icon: Icon }) => (
            <button
              key={label}
              className={`nav-item ${active === label ? 'active' : ''}`}
              onClick={() => {
                setActive(label)
                setMobileOpen(false)
              }}
            >
              <Icon size={18} />
              <span>{label}</span>
              {label === 'Fraud Detection' && kpis.fraud_findings_count > 0 && (
                <span className="nav-count">
                  {kpis.fraud_findings_count}
                </span>
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="security-card">
            <div className="security-icon">
              <Shield size={17} />
            </div>
            <div>
              <strong>Secure workspace</strong>
              <span>Your audit data stays local</span>
            </div>
          </div>

          <div className="profile">
            <div className="avatar">AP</div>
            <div className="profile-info">
              <strong>Audit Analyst</strong>
              <span>Administrator</span>
            </div>
            <ChevronDown size={16} className="muted-icon" />
          </div>
        </div>
      </aside>

      {mobileOpen && (
        <button
          className="mobile-overlay"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        />
      )}

      <main className="main-content">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="mobile-menu"
              onClick={() => setMobileOpen(true)}
              aria-label="Open menu"
            >
              <Menu size={21} />
            </button>
            <div className="breadcrumb">
              Workspace <span>/</span> <strong>{active}</strong>
            </div>
          </div>

          <div className="topbar-actions">
            <div className="system-status">
              <span className="status-dot" /> System operational
            </div>
            <button className="icon-button" aria-label="Search">
              <Search size={18} />
            </button>
            <button className="icon-button" aria-label="Notifications">
              <Bell size={18} />
            </button>
            <div className="top-avatar">A</div>
          </div>
        </header>

        <div className="page-content">
          <section className="welcome-row">
            <div>
              <div className="eyebrow">FINANCIAL INTELLIGENCE</div>
              <h1>
                {active === 'Overview' ? 'Audit overview' : active}
              </h1>
              <p className="page-description">
                Monitor financial integrity, detect anomalies and manage audit
                risks.
              </p>
            </div>

            <div className="header-buttons">
              <button
                className="secondary-button"
                onClick={() => {
                  fetchDashboard()
                  if (active === 'Fraud Detection') fetchFraud()
                }}
                disabled={loading || fraudLoading}
              >
                <RefreshCw
                  size={16}
                  className={loading || fraudLoading ? 'spin' : ''}
                />
                Refresh
              </button>

              <button
                className="primary-button"
                onClick={runAudit}
                disabled={running}
              >
                {running ? (
                  <LoaderCircle size={17} className="spin" />
                ) : (
                  <Activity size={17} />
                )}
                {running ? 'Running audit...' : 'Run audit'}
              </button>
            </div>
          </section>

          {notice && (
            <div className="notice">
              <CheckCircle2 size={17} />
              {notice}
              <button onClick={() => setNotice('')} aria-label="Dismiss">
                <X size={16} />
              </button>
            </div>
          )}

          {error && (
            <div className="error-banner">
              <AlertTriangle size={19} />
              <div>
                <strong>Backend connection unavailable</strong>
                <span>
                  {error}. Start the FastAPI server and refresh.
                </span>
              </div>
              <button className="secondary-button" onClick={fetchDashboard}>
                Retry
              </button>
            </div>
          )}

          {active === 'Overview' && renderOverview()}
          {active === 'Fraud Detection' && renderFraudDetection()}
          {active === 'Vendor Risks' && <VendorRisks />}
          {active === 'Audit Execution' && <AuditExecution />}
          {active === 'Reports' && <Reports />}
          {active === 'Settings' && <Settings />}
          {active === 'Data Upload' && <DataUpload />}
          {active === 'AI Assistant' && <Assistant />}

          {!['Overview', 'Fraud Detection', 'Vendor Risks', 'Audit Execution', 'Reports', 'AI Assistant', 'Settings', 'Data Upload'].includes(active) && (
            <section className="panel coming-soon">
              <ShieldCheck size={35} />
              <h2>{active}</h2>
              <p>This module is next in the AuditPilot development plan.</p>
            </section>
          )}

          <footer className="page-footer">
            <span>
              AuditPilot <span className="footer-separator">·</span> Financial
              Audit &amp; Risk Intelligence
            </span>
            <span>
              <ShieldCheck size={14} /> Evidence-based audit analytics
            </span>
          </footer>
        </div>
      </main>
    </div>
  )
}

export default App
