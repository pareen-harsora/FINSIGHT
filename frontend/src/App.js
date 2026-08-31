/* eslint-disable */
// @ts-nocheck

import React, { useState, useRef, useEffect } from 'react';

const API = 'http://localhost:8000';

function ChatTab() {
  const [messages, setMessages] = useState([
    {
      id: '0',
      role: 'assistant',
      content: 'Welcome to FinSight! Upload financial documents then ask me questions about them.\n\nTry:\n- "What are the main risks in this fund?"\n- "Summarize this document"\n- "Is the outlook bullish or bearish?"',
      timestamp: new Date()
    }
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const sendMessage = async () => {
    if (!input.trim() || loading) return;

    const userMsg = {
      id: Date.now().toString(),
      role: 'user',
      content: input,
      timestamp: new Date()
    };

    setMessages(prev => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    try {
      const res = await fetch(`${API}/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: input })
      });

      const data = await res.json();

      if (!res.ok) throw new Error(data.detail || 'Something went wrong');

      setMessages(prev => [...prev, {
        id: Date.now().toString(),
        role: 'assistant',
        content: data.response,
        confidence: data.confidence,
        tools_used: data.tools_used,
        latency_ms: data.latency_ms,
        sources: data.sources,
        timestamp: new Date()
      }]);

    } catch (err) {
      setMessages(prev => [...prev, {
        id: Date.now().toString(),
        role: 'assistant',
        content: `Error: ${err.message}`,
        timestamp: new Date()
      }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '80vh' }}>
      <div style={{ flex: 1, overflowY: 'auto', padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        {messages.map(msg => (
          <div key={msg.id} style={{ display: 'flex', justifyContent: msg.role === 'user' ? 'flex-end' : 'flex-start' }}>
            <div style={{
              maxWidth: '75%',
              padding: '12px 16px',
              borderRadius: '12px',
              backgroundColor: msg.role === 'user' ? '#1a56db' : '#f3f4f6',
              color: msg.role === 'user' ? 'white' : '#111827'
            }}>
              <div style={{ whiteSpace: 'pre-wrap', fontSize: '14px' }}>{msg.content}</div>

              {msg.role === 'assistant' && msg.confidence !== undefined && (
                <div style={{ marginTop: '8px', paddingTop: '8px', borderTop: '1px solid #e5e7eb', fontSize: '12px', color: '#6b7280' }}>
                  <span style={{
                    padding: '2px 8px',
                    borderRadius: '12px',
                    marginRight: '8px',
                    backgroundColor: msg.confidence >= 0.7 ? '#d1fae5' : '#fef3c7',
                    color: msg.confidence >= 0.7 ? '#065f46' : '#92400e'
                  }}>
                    Confidence: {Math.round(msg.confidence * 100)}%
                  </span>
                  {msg.latency_ms && <span>⚡ {msg.latency_ms}ms</span>}
                  {msg.tools_used && msg.tools_used.length > 0 && (
                    <div style={{ marginTop: '4px' }}>🔧 Tools: {msg.tools_used.join(', ')}</div>
                  )}
                  {msg.sources && msg.sources.length > 0 && (
                    <div style={{ marginTop: '4px' }}>📄 Sources: {msg.sources.join(', ')}</div>
                  )}
                </div>
              )}
            </div>
          </div>
        ))}

        {loading && (
          <div style={{ display: 'flex', justifyContent: 'flex-start' }}>
            <div style={{ padding: '12px 16px', backgroundColor: '#f3f4f6', borderRadius: '12px', color: '#6b7280' }}>
              🤔 Researching your question...
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div style={{ padding: '16px', borderTop: '1px solid #e5e7eb', display: 'flex', gap: '8px' }}>
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyPress={e => e.key === 'Enter' && sendMessage()}
          placeholder="Ask about your financial documents..."
          disabled={loading}
          style={{
            flex: 1,
            padding: '10px',
            border: '1px solid #d1d5db',
            borderRadius: '8px',
            fontSize: '14px',
            fontFamily: 'inherit'
          }}
        />
        <button
          onClick={sendMessage}
          disabled={loading || !input.trim()}
          style={{
            padding: '10px 20px',
            backgroundColor: loading || !input.trim() ? '#9ca3af' : '#1a56db',
            color: 'white',
            border: 'none',
            borderRadius: '8px',
            cursor: loading || !input.trim() ? 'not-allowed' : 'pointer',
            fontSize: '14px'
          }}
        >
          Send
        </button>
      </div>
    </div>
  );
}

function DocumentsTab() {
  const [documents, setDocuments] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState('');
  const fileRef = useRef(null);

  const fetchDocs = async () => {
    try {
      const res = await fetch(`${API}/documents`);
      const data = await res.json();
      setDocuments(data.documents || []);
    } catch (e) {}
  };

  useEffect(() => {
    fetchDocs();
    const interval = setInterval(fetchDocs, 5000);
    return () => clearInterval(interval);
  }, []);

  const uploadFile = async (file) => {
    setUploading(true);
    setMessage('');
    const form = new FormData();
    form.append('file', file);
    try {
      const res = await fetch(`${API}/documents/upload`, { method: 'POST', body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Upload failed');
      setMessage(`✅ ${data.filename} indexed successfully (${data.chunks_created} chunks)`);
      fetchDocs();
    } catch (e) {
      setMessage(`❌ ${e.message}`);
    } finally {
      setUploading(false);
    }
  };

  const statusColor = (s) => ({ indexed: '#065f46', processing: '#92400e', failed: '#991b1b' }[s] || '#374151');
  const statusBg = (s) => ({ indexed: '#d1fae5', processing: '#fef3c7', failed: '#fee2e2' }[s] || '#f3f4f6');

  return (
    <div style={{ padding: '24px' }}>
      <h2 style={{ marginBottom: '16px', color: '#111827' }}>Document Manager</h2>

      <div
        onClick={() => fileRef.current?.click()}
        style={{
          border: '2px dashed #d1d5db',
          borderRadius: '12px',
          padding: '32px',
          textAlign: 'center',
          cursor: 'pointer',
          marginBottom: '16px',
          backgroundColor: '#f9fafb'
        }}
      >
        <div style={{ fontSize: '32px' }}>📁</div>
        <div style={{ fontWeight: '500', marginTop: '8px', color: '#374151' }}>
          {uploading ? 'Processing...' : 'Click to upload PDF or TXT'}
        </div>
        <div style={{ color: '#6b7280', fontSize: '13px', marginTop: '4px' }}>Maximum 50MB</div>
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,.txt"
          onChange={e => e.target.files && e.target.files[0] && uploadFile(e.target.files[0])}
          style={{ display: 'none' }}
        />
      </div>

      {message && (
        <div style={{
          padding: '12px',
          borderRadius: '8px',
          marginBottom: '16px',
          fontSize: '14px',
          backgroundColor: message.startsWith('✅') ? '#d1fae5' : '#fee2e2'
        }}>
          {message}
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        {documents.length === 0 ? (
          <div style={{ color: '#6b7280', textAlign: 'center', padding: '32px' }}>
            No documents yet. Upload a PDF to get started.
          </div>
        ) : documents.map(doc => (
          <div key={doc.id} style={{
            padding: '16px',
            border: '1px solid #e5e7eb',
            borderRadius: '8px',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            backgroundColor: 'white'
          }}>
            <div>
              <div style={{ fontWeight: '500', color: '#111827' }}>📄 {doc.filename}</div>
              <div style={{ fontSize: '12px', color: '#6b7280', marginTop: '4px' }}>
                {doc.chunk_count} chunks · {Math.round((doc.file_size_bytes || 0) / 1024)}KB
              </div>
            </div>
            <span style={{
              padding: '4px 12px',
              borderRadius: '12px',
              fontSize: '12px',
              fontWeight: '500',
              backgroundColor: statusBg(doc.status),
              color: statusColor(doc.status)
            }}>
              {doc.status}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function DashboardTab() {
  const [stats, setStats] = useState(null);

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const res = await fetch(`${API}/stats`);
        const data = await res.json();
        setStats(data);
      } catch (e) {}
    };
    fetchStats();
    const interval = setInterval(fetchStats, 10000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div style={{ padding: '24px' }}>
      <h2 style={{ marginBottom: '16px', color: '#111827' }}>System Dashboard</h2>

      {stats ? (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px', marginBottom: '24px' }}>
            {[
              { label: 'Documents Indexed', value: stats.total_documents },
              { label: 'Total Chunks', value: stats.total_chunks },
              { label: 'Queries Processed', value: stats.total_queries },
              { label: 'Avg Confidence', value: `${Math.round((stats.avg_confidence || 0) * 100)}%` }
            ].map(card => (
              <div key={card.label} style={{
                padding: '20px',
                border: '1px solid #e5e7eb',
                borderRadius: '12px',
                textAlign: 'center',
                backgroundColor: 'white'
              }}>
                <div style={{ fontSize: '28px', fontWeight: '700', color: '#1a56db' }}>{card.value}</div>
                <div style={{ fontSize: '13px', color: '#6b7280', marginTop: '4px' }}>{card.label}</div>
              </div>
            ))}
          </div>

          <div style={{ padding: '16px', backgroundColor: '#eff6ff', borderRadius: '8px', fontSize: '14px', color: '#1e40af' }}>
            📊 Live metrics at{' '}
            <a href="http://localhost:3001" target="_blank" rel="noreferrer" style={{ color: '#1a56db' }}>
              Grafana (localhost:3001)
            </a>
            {' '}· Login: admin / admin
          </div>
        </>
      ) : (
        <div style={{ color: '#6b7280', textAlign: 'center', padding: '32px' }}>Loading stats...</div>
      )}
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState('chat');

  return (
    <div style={{ maxWidth: '1000px', margin: '0 auto', padding: '24px', fontFamily: 'system-ui, sans-serif' }}>
      <div style={{ marginBottom: '24px', textAlign: 'center' }}>
        <h1 style={{ fontSize: '28px', fontWeight: '700', color: '#111827', margin: 0 }}>
          📈 FinSight
        </h1>
        <p style={{ color: '#6b7280', marginTop: '4px', fontSize: '14px' }}>
          AI-Powered Financial Research Assistant
        </p>
      </div>

      <div style={{ display: 'flex', gap: '4px', borderBottom: '1px solid #e5e7eb' }}>
        {[
          { id: 'chat', label: '💬 Research Chat' },
          { id: 'documents', label: '📁 Documents' },
          { id: 'dashboard', label: '📊 Dashboard' }
        ].map(t => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            style={{
              padding: '10px 20px',
              border: 'none',
              borderBottom: tab === t.id ? '2px solid #1a56db' : '2px solid transparent',
              backgroundColor: 'transparent',
              cursor: 'pointer',
              fontSize: '14px',
              fontWeight: tab === t.id ? '600' : '400',
              color: tab === t.id ? '#1a56db' : '#6b7280'
            }}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div style={{
        border: '1px solid #e5e7eb',
        borderTop: 'none',
        borderRadius: '0 0 12px 12px',
        backgroundColor: 'white',
        overflow: 'hidden'
      }}>
        {tab === 'chat' && <ChatTab />}
        {tab === 'documents' && <DocumentsTab />}
        {tab === 'dashboard' && <DashboardTab />}
      </div>
    </div>
  );
}