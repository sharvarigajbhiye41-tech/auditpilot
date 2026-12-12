import { useState } from 'react'
import {
  Upload, FileText, CheckCircle2, AlertTriangle,
  RefreshCw, Database, ShieldCheck, Play
} from 'lucide-react'

const datasets = [
  {
    name: 'ledger.csv',
    label: 'Transaction Ledger',
    description: 'Payment and transaction records',
    columns: 'transaction_id, date, vendor_id, amount, description, approved_by, employee_id',
  },
  {
    name: 'vendors.csv',
    label: 'Vendor Master',
    description: 'Vendor details and bank information',
    columns: 'vendor_id, vendor_name, bank_account, is_ghost',
  },
  {
    name: 'employees.csv',
    label: 'Employee Master',
    description: 'Employee details and bank information',
    columns: 'employee_id, employee_name, bank_account',
  },
  {
    name: 'trial_balance.csv',
    label: 'Trial Balance',
    description: 'Debit and credit account balances',
    columns: 'account, debit, credit',
  },
  {
    name: 'financials.csv',
    label: 'Financial Data',
    description: 'Financial revenue records',
    columns: 'date, revenue',
  },
]

const MAX_SIZE = 20 * 1024 * 1024

export default function DataUpload() {
  const [datasetName, setDatasetName] = useState('ledger.csv')
  const [file, setFile] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [uploadResult, setUploadResult] = useState(null)
  const [auditRunning, setAuditRunning] = useState(false)
  const [auditResult, setAuditResult] = useState(null)

  const selectedDataset = datasets.find(
    (dataset) => dataset.name === datasetName
  )

  function chooseFile(event) {
    const selected = event.target.files?.[0]
    setError('')
    setSuccess('')
    setUploadResult(null)
    setAuditResult(null)
    setConfirming(false)

    if (!selected) {
      setFile(null)
      return
    }

    if (!selected.name.toLowerCase().endsWith('.csv')) {
      setFile(null)
      setError('Only CSV files are accepted.')
      event.target.value = ''
      return
    }

    if (selected.size === 0) {
      setFile(null)
      setError('The selected file is empty.')
      event.target.value = ''
      return
    }

    if (selected.size > MAX_SIZE) {
      setFile(null)
      setError('File size must not exceed 20 MB.')
      event.target.value = ''
      return
    }

    setFile(selected)
  }

  async function uploadDataset(confirmOverwrite = false) {
    if (!file) {
      setError('Please select a CSV file first.')
      return
    }

    setUploading(true)
    setError('')
    setSuccess('')

    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('dataset_name', datasetName)
      formData.append('confirm_overwrite', String(confirmOverwrite))

      const response = await fetch('/api/upload', {
        method: 'POST',
        body: formData,
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : JSON.stringify(data.detail || data)
        )
      }

      setUploadResult(data)

      if (
        data.requires_confirmation === true ||
        data.status === 'staged'
      ) {
        setConfirming(true)
        setSuccess(
          data.message ||
          `${datasetName} is staged. Confirm before activating it.`
        )
      } else {
        setConfirming(false)
        setSuccess(
          data.message ||
          data.status ||
          `${datasetName} uploaded successfully.`
        )
        setFile(null)

        const input = document.getElementById('auditpilot-csv-file')
        if (input) input.value = ''
      }
    } catch (err) {
      setError(err.message || 'Upload failed.')
    } finally {
      setUploading(false)
    }
  }

  async function runAudit() {
    setAuditRunning(true)
    setError('')
    setAuditResult(null)

    try {
      const response = await fetch('/api/audit/run', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          invoke_agents: false,
          generate_reports: false,
        }),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || 'Audit execution failed.')
      }

      setAuditResult(data)
    } catch (err) {
      setError(err.message || 'Unable to run audit.')
    } finally {
      setAuditRunning(false)
    }
  }

  const classification = auditResult?.classification || {}
  const riskCounts = classification.risk_counts || {}

  return (
    <div className="upload-page">
      <div className="upload-heading">
        <div>
          <h2>Data Upload Centre</h2>
          <p>Upload and validate financial datasets for AuditPilot.</p>
        </div>

        <span className="upload-security-badge">
          <ShieldCheck size={17} />
          Secure CSV validation
        </span>
      </div>

      <div className="upload-info-grid">
        <article className="upload-info-card">
          <Database size={22} />
          <div>
            <strong>5 supported datasets</strong>
            <small>Ledger, vendors, employees and financial data</small>
          </div>
        </article>

        <article className="upload-info-card">
          <ShieldCheck size={22} />
          <div>
            <strong>20 MB maximum</strong>
            <small>Backend file-size validation</small>
          </div>
        </article>

        <article className="upload-info-card">
          <FileText size={22} />
          <div>
            <strong>CSV format</strong>
            <small>UTF-8 encoded files required</small>
          </div>
        </article>
      </div>

      {error && (
        <div className="upload-alert error">
          <AlertTriangle size={19} />
          <span>{error}</span>
        </div>
      )}

      {success && (
        <div className="upload-alert success">
          <CheckCircle2 size={19} />
          <span>{success}</span>
        </div>
      )}

      <section className="panel upload-main-panel">
        <div className="upload-section-heading">
          <div>
            <h3>Upload a dataset</h3>
            <p>Select the dataset category and corresponding CSV file.</p>
          </div>
          <Upload size={23} />
        </div>

        <div className="upload-field">
          <label htmlFor="dataset-type">Dataset category</label>
          <select
            id="dataset-type"
            value={datasetName}
            onChange={(event) => {
              setDatasetName(event.target.value)
              setConfirming(false)
              setUploadResult(null)
              setSuccess('')
              setError('')
            }}
            disabled={uploading}
          >
            {datasets.map((dataset) => (
              <option key={dataset.name} value={dataset.name}>
                {dataset.label} ({dataset.name})
              </option>
            ))}
          </select>
          <small>{selectedDataset?.description}</small>
        </div>

        <div className="upload-schema">
          <strong>Required CSV columns</strong>
          <p>{selectedDataset?.columns}</p>
        </div>

        <label className="upload-dropzone" htmlFor="auditpilot-csv-file">
          <Upload size={34} />
          <strong>
            {file ? file.name : 'Choose your CSV file'}
          </strong>
          <span>
            {file
              ? `${(file.size / 1024).toFixed(1)} KB`
              : 'Click to browse files · CSV only · Maximum 20 MB'}
          </span>
          <input
            id="auditpilot-csv-file"
            type="file"
            accept=".csv,text/csv"
            onChange={chooseFile}
            disabled={uploading}
          />
        </label>

        {file && (
          <div className="upload-selected-file">
            <FileText size={20} />
            <div>
              <strong>{file.name}</strong>
              <small>{(file.size / 1024).toFixed(1)} KB</small>
            </div>
            <button
              onClick={() => {
                setFile(null)
                setConfirming(false)
                const input = document.getElementById('auditpilot-csv-file')
                if (input) input.value = ''
              }}
              disabled={uploading}
            >
              Remove
            </button>
          </div>
        )}

        {!confirming ? (
          <button
            className="upload-submit-button"
            onClick={() => uploadDataset(false)}
            disabled={!file || uploading}
          >
            {uploading ? (
              <>
                <RefreshCw size={18} className="upload-spin" />
                Uploading and validating...
              </>
            ) : (
              <>
                <Upload size={18} />
                Upload and validate dataset
              </>
            )}
          </button>
        ) : (
          <div className="upload-confirm-box">
            <AlertTriangle size={22} />
            <div>
              <strong>Confirmation required</strong>
              <p>
                The backend has requested confirmation before activating
                this dataset. Confirming may replace the existing dataset.
              </p>
              <div className="upload-confirm-actions">
                <button
                  className="upload-confirm-button"
                  onClick={() => uploadDataset(true)}
                  disabled={uploading}
                >
                  {uploading ? 'Activating...' : 'Confirm and activate'}
                </button>
                <button
                  className="upload-cancel-button"
                  onClick={() => {
                    setConfirming(false)
                    setSuccess('Activation cancelled. The staged upload was not activated.')
                  }}
                  disabled={uploading}
                >
                  Cancel
                </button>
              </div>
            </div>
          </div>
        )}
      </section>

      <section className="panel upload-datasets-panel">
        <div className="upload-section-heading">
          <div>
            <h3>Supported datasets</h3>
            <p>Choose the correct category for your CSV file.</p>
          </div>
          <Database size={22} />
        </div>

        <div className="upload-dataset-list">
          {datasets.map((dataset) => (
            <button
              className={`upload-dataset-item ${datasetName === dataset.name ? 'selected' : ''}`}
              key={dataset.name}
              onClick={() => {
                setDatasetName(dataset.name)
                setConfirming(false)
                setUploadResult(null)
                setSuccess('')
                setError('')
              }}
            >
              <FileText size={19} />
              <span>
                <strong>{dataset.label}</strong>
                <small>{dataset.name}</small>
              </span>
              {datasetName === dataset.name && (
                <CheckCircle2 size={18} />
              )}
            </button>
          ))}
        </div>
      </section>

      {uploadResult && !confirming && (
        <section className="panel upload-result-panel">
          <h3>Upload response</h3>
          <pre>{JSON.stringify(uploadResult, null, 2)}</pre>
        </section>
      )}

      <section className="panel upload-audit-panel">
        <div>
          <h3>Run audit on current datasets</h3>
          <p>
            Execute the deterministic audit checks on the datasets currently
            active in the backend.
          </p>
        </div>

        <button
          className="upload-audit-button"
          onClick={runAudit}
          disabled={auditRunning}
        >
          {auditRunning ? (
            <RefreshCw size={17} className="upload-spin" />
          ) : (
            <Play size={17} />
          )}
          {auditRunning ? 'Running audit...' : 'Run audit'}
        </button>

        {auditResult && (
          <div className="upload-audit-result">
            <strong>Audit status: {auditResult.status}</strong>
            <div>
              <span>Overall risk: {classification.overall_status || 'Unavailable'}</span>
              <span>Transactions: {Number(classification.ledger_row_count || 0).toLocaleString('en-IN')}</span>
              <span>Confirmed violations: {Number(classification.confirmed_violation_count || 0).toLocaleString('en-IN')}</span>
            </div>
            <div className="upload-risk-counts">
              {['Critical', 'High', 'Medium', 'Low'].map((level) => (
                <span key={level}>
                  {level}: {riskCounts[level] || 0}
                </span>
              ))}
            </div>
          </div>
        )}
      </section>

      <div className="upload-note">
        <ShieldCheck size={17} />
        <span>
          Upload validation is performed by the backend. Existing datasets
          are backed up when an overwrite is confirmed.
        </span>
      </div>
    </div>
  )
}
