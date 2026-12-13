import { useState, useRef, useEffect } from 'react'
import {
  Bot, Send, User, Sparkles, RefreshCw,
  AlertTriangle, Trash2
} from 'lucide-react'

const suggestions = [
  'Explain the critical audit findings.',
  'Which vendors have the highest financial risk?',
  'What is the total financial exposure?',
  'What should the auditor investigate next?',
]


function FormattedAnswer({ text }) {
  const lines = String(text || "").split("\n");
  const elements = [];
  let listItems = [];
  let listType = null;

  function flushList() {
    if (!listItems.length) return;
    const Tag = listType === "number" ? "ol" : "ul";
    elements.push(
      <Tag key={`list-${elements.length}`}>
        {listItems.map((item, index) => <li key={index}>{item}</li>)}
      </Tag>
    );
    listItems = [];
    listType = null;
  }

  lines.forEach((raw, index) => {
    const line = raw.trim();

    if (!line) {
      flushList();
      return;
    }

    const heading = line.match(/^#{1,3}\s+(.+)$/);
    const bullet = line.match(/^[-*•]\s+(.+)$/);
    const numbered = line.match(/^\d+[.)]\s+(.+)$/);

    if (heading) {
      flushList();
      elements.push(<h4 key={`heading-${index}`}>{heading[1]}</h4>);
    } else if (bullet || numbered) {
      const type = numbered ? "number" : "bullet";
      if (listType && listType !== type) flushList();
      listType = type;
      listItems.push((bullet || numbered)[1]);
    } else {
      flushList();
      elements.push(<p key={`paragraph-${index}`}>{line}</p>);
    }
  });

  flushList();
  return <div className="assistant-formatted-answer">{elements}</div>;
}

export default function Assistant() {
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content:
        'Hello! I am AuditPilot AI Assistant. Ask me questions about audit findings, fraud risks, vendors, financial exposure and investigation recommendations.',
    },
  ])

  const [question, setQuestion] = useState('')
  const [includeAI, setIncludeAI] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  async function sendMessage(value = question) {
    const cleanQuestion = value.trim()

    if (!cleanQuestion || loading) return

    setMessages((previous) => [
      ...previous,
      { role: 'user', content: cleanQuestion },
    ])

    setQuestion('')
    setError('')
    setLoading(true)

    try {
      const response = await fetch('/api/assistant/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          question: cleanQuestion,
          include_ai: includeAI,
        }),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : JSON.stringify(data.detail || data)
        )
      }

      const answer =
        data.answer ||
        data.response ||
        data.message ||
        data.result ||
        'The backend returned a response without an answer field.'

      setMessages((previous) => [
        ...previous,
        {
          role: 'assistant',
          content:
            typeof answer === 'string'
              ? answer
              : JSON.stringify(answer, null, 2),
          status: data.status,
          aiAvailable: data.ai_available,
        },
      ])
    } catch (err) {
      setError(err.message || 'Unable to connect to AuditPilot.')
    } finally {
      setLoading(false)
    }
  }

  function handleKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      sendMessage()
    }
  }

  function clearChat() {
    setMessages([
      {
        role: 'assistant',
        content: 'Chat cleared. What would you like to investigate?',
      },
    ])
    setError('')
  }

  return (
    <div className="assistant-page">
      <div className="assistant-heading">
        <div>
          <h2>AI Audit Assistant</h2>
          <p>Ask questions and explore evidence from your financial audit.</p>
        </div>

        <div className="assistant-online">
          <span />
          Backend connected
        </div>
      </div>

      <section className="panel assistant-chat-panel">
        <div className="assistant-chat-header">
          <div className="assistant-avatar">
            <Bot size={23} />
          </div>
          <div>
            <strong>AuditPilot Assistant</strong>
            <small>Financial Audit & Risk Copilot</small>
          </div>

          <button
            className="assistant-clear"
            onClick={clearChat}
            disabled={loading}
            title="Clear conversation"
          >
            <Trash2 size={17} />
            Clear
          </button>
        </div>

        <div className="assistant-messages">
          {messages.map((message, index) => (
            <div
              className={`assistant-message ${message.role}`}
              key={index}
            >
              <div className="assistant-message-avatar">
                {message.role === 'assistant' ? (
                  <Bot size={18} />
                ) : (
                  <User size={18} />
                )}
              </div>

              <div className="assistant-message-content">
                <span className="assistant-message-name">
                  {message.role === 'assistant' ? 'AuditPilot' : 'You'}
                </span>

                <div className="assistant-message-bubble">
                  {message.role === 'assistant' ? <FormattedAnswer text={message.content} /> : message.content}
                </div>

                {message.status && (
                  <small className="assistant-response-status">
                    Response status: {message.status}
                    {message.aiAvailable === false
                      ? ' · Deterministic fallback used'
                      : ''}
                  </small>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="assistant-message assistant">
              <div className="assistant-message-avatar">
                <Bot size={18} />
              </div>
              <div className="assistant-message-content">
                <span className="assistant-message-name">AuditPilot</span>
                <div className="assistant-typing">
                  <RefreshCw size={16} className="assistant-spin" />
                  Analysing audit evidence...
                </div>
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        {error && (
          <div className="assistant-error">
            <AlertTriangle size={17} />
            {error}
          </div>
        )}

        <div className="assistant-suggestions">
          <span>Suggested questions</span>
          <div>
            {suggestions.map((item) => (
              <button
                key={item}
                onClick={() => sendMessage(item)}
                disabled={loading}
              >
                {item}
              </button>
            ))}
          </div>
        </div>

        <div className="assistant-input-area">
          <label className="assistant-ai-toggle">
            <input
              type="checkbox"
              checked={includeAI}
              onChange={(event) => setIncludeAI(event.target.checked)}
              disabled={loading}
            />
            <Sparkles size={15} />
            Enable AI analysis
          </label>

          <div className="assistant-input-row">
            <textarea
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask anything about your audit..."
              rows={2}
              disabled={loading}
            />

            <button
              className="assistant-send-button"
              onClick={() => sendMessage()}
              disabled={loading || !question.trim()}
            >
              <Send size={18} />
              Send
            </button>
          </div>

          <small className="assistant-input-note">
            Press Enter to send · Shift + Enter for a new line.
            Verify important audit decisions against original evidence.
          </small>
        </div>
      </section>
    </div>
  )
}
