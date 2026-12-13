import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle, Building2, ChevronDown, ChevronUp,
  RefreshCw, Search, ShieldAlert, Users
} from 'lucide-react'

const money = (value) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(Number(value || 0))

const number = (value) => Number(value || 0).toLocaleString('en-IN')

const EMPTY_VENDORS = []

function VendorRisks() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [severity, setSeverity] = useState('All')
  const [category, setCategory] = useState('All')
  const [expanded, setExpanded] = useState(null)

  async function loadVendors() {
    setLoading(true)
    setError('')

    try {
      const response = await fetch('/api/vendors/risks')
      if (!response.ok) {
        throw new Error(`Vendor API failed (${response.status})`)
      }
      setData(await response.json())
    } catch (err) {
      setError(err.message || 'Unable to load vendor risks.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    // Load vendor risk data when this page is first opened.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadVendors()
  }, [])

  const vendors = data?.vendors ?? EMPTY_VENDORS

  const filteredVendors = useMemo(() => {
    return vendors.filter((vendor) => {
      const text = [
        vendor.vendor_id,
        vendor.vendor_name,
        vendor.bank_account,
        vendor.risk_category,
      ].join(' ').toLowerCase()

      const matchesSearch = text.includes(search.toLowerCase())
      const matchesSeverity =
        severity === 'All' || vendor.risk_severity === severity
      const matchesCategory =
        category === 'All' || vendor.risk_category === category

      return matchesSearch && matchesSeverity && matchesCategory
    })
  }, [vendors, search, severity, category])

  const ghostCount = vendors.filter(
    (v) => v.risk_category === 'Ghost Vendor'
  ).length

  const overlapCount = vendors.filter(
    (v) => v.risk_category === 'Employee Bank Overlap'
  ).length

  return (
    <div className="vendor-page">
      <div className="vendor-intro">
        <div>
          <h2>Vendor risk intelligence</h2>
          <p>
            Identify suspicious vendors, employee bank overlaps and
            potentially fraudulent payments.
          </p>
        </div>
        <button className="secondary-button" onClick={loadVendors} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'spin' : ''} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="error-banner">
          <AlertTriangle size={18} />
          <div>
            <strong>Unable to load vendor data</strong>
            <span>{error}</span>
          </div>
          <button className="secondary-button" onClick={loadVendors}>Retry</button>
        </div>
      )}

      <div className="vendor-summary-grid">
        <article className="vendor-stat-card">
          <div className="vendor-stat-icon purple"><Building2 size={21} /></div>
          <span>Risky vendors</span>
          <strong>{loading ? '—' : number(data?.summary?.risky_vendor_count)}</strong>
          <small>Vendors requiring investigation</small>
        </article>

        <article className="vendor-stat-card">
          <div className="vendor-stat-icon red"><ShieldAlert size={21} /></div>
          <span>Total financial exposure</span>
          <strong>{loading ? '—' : money(data?.summary?.total_exposure)}</strong>
          <small>Exposure associated with flagged vendors</small>
        </article>

        <article className="vendor-stat-card">
          <div className="vendor-stat-icon amber"><AlertTriangle size={21} /></div>
          <span>Ghost vendors</span>
          <strong>{loading ? '—' : number(ghostCount)}</strong>
          <small>Vendors marked as ghost in the register</small>
        </article>

        <article className="vendor-stat-card">
          <div className="vendor-stat-icon blue"><Users size={21} /></div>
          <span>Employee bank overlaps</span>
          <strong>{loading ? '—' : number(overlapCount)}</strong>
          <small>Vendor accounts matching employees</small>
        </article>
      </div>

      <section className="panel vendor-table-panel">
        <div className="panel-heading vendor-table-heading">
          <div>
            <h3>Flagged vendor register</h3>
            <p>
              {loading ? 'Loading vendors...' : `${filteredVendors.length} of ${vendors.length} vendors displayed`}
            </p>
          </div>
          <span className="panel-badge">LIVE API DATA</span>
        </div>

        <div className="vendor-filters">
          <div className="vendor-search">
            <Search size={17} />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search vendor, ID or bank account..."
            />
          </div>

          <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="All">All severities</option>
            <option value="Critical">Critical</option>
            <option value="High">High</option>
            <option value="Medium">Medium</option>
            <option value="Low">Low</option>
          </select>

          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="All">All categories</option>
            <option value="Ghost Vendor">Ghost Vendor</option>
            <option value="Employee Bank Overlap">Employee Bank Overlap</option>
          </select>
        </div>

        {loading ? (
          <div className="vendor-empty">Loading vendor risk records...</div>
        ) : filteredVendors.length === 0 ? (
          <div className="vendor-empty">No matching vendors found.</div>
        ) : (
          <div className="vendor-table-scroll">
            <table className="vendor-table">
              <thead>
                <tr>
                  <th>Vendor</th>
                  <th>Risk category</th>
                  <th>Severity</th>
                  <th>Bank account</th>
                  <th>Transactions</th>
                  <th>Exposure</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {filteredVendors.map((vendor) => {
                  const isExpanded = expanded === vendor.vendor_id

                  return (
                    <>
                      <tr key={vendor.vendor_id}>
                        <td>
                          <div className="vendor-name-cell">
                            <strong>{vendor.vendor_name}</strong>
                            <span>{vendor.vendor_id}</span>
                          </div>
                        </td>
                        <td>{vendor.risk_category}</td>
                        <td>
                          <span className={`severity-badge ${vendor.risk_severity?.toLowerCase()}`}>
                            {vendor.risk_severity}
                          </span>
                        </td>
                        <td>{vendor.bank_account}</td>
                        <td>{number(vendor.transaction_count)}</td>
                        <td className="vendor-exposure">{money(vendor.total_exposure)}</td>
                        <td>
                          <button
                            className="vendor-expand-button"
                            onClick={() => setExpanded(isExpanded ? null : vendor.vendor_id)}
                          >
                            {isExpanded ? <ChevronUp size={17} /> : <ChevronDown size={17} />}
                            {isExpanded ? 'Hide' : 'View'}
                          </button>
                        </td>
                      </tr>

                      {isExpanded && (
                        <tr key={`${vendor.vendor_id}-details`} className="vendor-detail-row">
                          <td colSpan="7">
                            <div className="vendor-detail-content">
                              <h4>Risk explanation</h4>
                              <p>{vendor.risk_explanation}</p>

                              {vendor.shared_employee_ids?.length > 0 && (
                                <div className="shared-employees">
                                  <strong>Matched employee IDs:</strong>
                                  {vendor.shared_employee_ids.join(', ')}
                                </div>
                              )}

                              <h4>Related transactions</h4>
                              <div className="related-transactions">
                                {(vendor.related_transactions || []).map((transaction) => (
                                  <div className="related-transaction" key={transaction.transaction_id}>
                                    <strong>{transaction.transaction_id}</strong>
                                    <span>{transaction.date}</span>
                                    <span>{money(transaction.amount)}</span>
                                    <span>Employee: {transaction.employee_id}</span>
                                    <span>Approved by: {transaction.approved_by}</span>
                                  </div>
                                ))}
                              </div>
                              <small>
                                Showing transactions returned by the vendor-risk API.
                              </small>
                            </div>
                          </td>
                        </tr>
                      )}
                    </>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export default VendorRisks
