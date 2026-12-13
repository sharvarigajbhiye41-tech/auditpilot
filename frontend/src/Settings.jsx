import { useEffect, useState } from 'react'
import {
  Settings as SettingsIcon,
  RefreshCw,
  AlertTriangle,
  ShieldCheck,
  Database,
  Info,
  Lock,
} from 'lucide-react'

const sensitivePattern = /password|secret|token|api.?key|credential|private.?key/i

function formatLabel(value) {
  return String(value)
    .replace(/_/g, ' ')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function formatValue(value) {
  if (value === null || value === undefined) return 'Not configured'
  if (typeof value === 'boolean') return value ? 'Enabled' : 'Disabled'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function SettingValue({ name, value }) {
  if (sensitivePattern.test(name)) {
    return (
      <div className="settings-value">
        <Lock size={14} />
        <span>Hidden for security</span>
      </div>
    )
  }

  if (value && typeof value === 'object' && !Array.isArray(value)) {
    return (
      <div className="settings-nested">
        {Object.entries(value).map(([key, item]) => (
          <div className="settings-row" key={key}>
            <span>{formatLabel(key)}</span>
            <SettingValue name={key} value={item} />
          </div>
        ))}
      </div>
    )
  }

  if (Array.isArray(value)) {
    return (
      <div className="settings-array">
        {value.length === 0
          ? 'No items'
          : value.map((item, index) => (
              <span key={index}>{formatValue(item)}</span>
            ))}
      </div>
    )
  }

  return (
    <span className={`settings-value ${typeof value === 'boolean' ? (value ? 'enabled' : 'disabled') : ''}`}>
      {formatValue(value)}
    </span>
  )
}

function Settings() {
  const [settings, setSettings] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [lastUpdated, setLastUpdated] = useState(null)

  async function loadSettings() {
    setLoading(true)
    setError('')

    try {
      const response = await fetch('/api/settings')
      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || 'Unable to load settings.')
      }

      setSettings(data)
      setLastUpdated(new Date())
    } catch (err) {
      setError(err.message || 'Settings could not be loaded.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    // Load the current server settings when the page is first opened.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadSettings()
  }, [])

  const sections = settings && typeof settings === 'object'
    ? Object.entries(settings)
    : []

  return (
    <div className="settings-page">
      <div className="settings-heading">
        <div>
          <h2>System Settings</h2>
          <p>View AuditPilot configuration and system information.</p>
        </div>

        <button
          className="settings-refresh"
          onClick={loadSettings}
          disabled={loading}
        >
          <RefreshCw size={16} className={loading ? 'settings-spin' : ''} />
          Refresh
        </button>
      </div>

      <div className="settings-overview-grid">
        <article className="settings-overview-card">
          <div className="settings-overview-icon">
            <SettingsIcon size={21} />
          </div>
          <div>
            <strong>Configuration</strong>
            <small>Backend settings</small>
          </div>
        </article>

        <article className="settings-overview-card">
          <div className="settings-overview-icon">
            <Database size={21} />
          </div>
          <div>
            <strong>Data & Audit</strong>
            <small>Audit system information</small>
          </div>
        </article>

        <article className="settings-overview-card">
          <div className="settings-overview-icon">
            <ShieldCheck size={21} />
          </div>
          <div>
            <strong>Security</strong>
            <small>Protected configuration values</small>
          </div>
        </article>
      </div>

      {error && (
        <div className="error-banner">
          <AlertTriangle size={18} />
          {error}
        </div>
      )}

      {loading ? (
        <section className="panel settings-empty">
          <RefreshCw size={25} className="settings-spin" />
          <p>Loading system settings...</p>
        </section>
      ) : settings && (
        <section className="panel settings-content">
          <div className="settings-section-heading">
            <div>
              <h3>Configuration details</h3>
              <p>Information returned by the AuditPilot backend.</p>
            </div>
            <Info size={21} />
          </div>

          {sections.length === 0 ? (
            <div className="settings-empty">
              No settings are currently available.
            </div>
          ) : (
            <div className="settings-sections">
              {sections.map(([key, value]) => (
                <article className="settings-section" key={key}>
                  <h4>{formatLabel(key)}</h4>

                  {value && typeof value === 'object' && !Array.isArray(value) ? (
                    <SettingValue name={key} value={value} />
                  ) : (
                    <div className="settings-row">
                      <span>{formatLabel(key)}</span>
                      <SettingValue name={key} value={value} />
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}

          {lastUpdated && (
            <p className="settings-updated">
              Last refreshed: {lastUpdated.toLocaleString()}
            </p>
          )}
        </section>
      )}

      <div className="settings-security-note">
        <Lock size={17} />
        <span>
          Sensitive configuration values are hidden in this interface.
          This page currently provides read-only settings information.
        </span>
      </div>
    </div>
  )
}

export default Settings
