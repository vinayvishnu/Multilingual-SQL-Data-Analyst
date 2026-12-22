import { useState, useEffect, useCallback, useRef } from 'react';
import axios from 'axios';
import {
  Database,
  Upload,
  Sparkles,
  Copy,
  Check,
  Terminal,
  BarChart3,
  LineChart as LineIcon,
  PieChart as PieIcon,
  Table as TableIcon,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  History,
  ChevronDown,
  ChevronRight,
  Cpu,
  Mic,
  MicOff,
} from 'lucide-react';
import { LANGUAGES, t, isRTL } from './i18n';
import ChartRenderer from './components/ChartRenderer';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000';

const SPEECH_LOCALES = {
  auto: 'en-IN',
  en: 'en-IN',
  hi: 'hi-IN',
  mr: 'mr-IN',
  romanized: 'hi-IN',
  bn: 'bn-IN',
  ta: 'ta-IN',
  te: 'te-IN',
  kn: 'kn-IN',
  ml: 'ml-IN',
  gu: 'gu-IN',
  pa: 'pa-IN',
  ur: 'ur-IN',
};

const EXAMPLE_PROMPTS = [
  { label: 'Top products (EN)', text: 'Show top 5 products by total revenue' },
  { label: 'Monthly trend (EN)', text: 'Show monthly revenue trend over order_date' },
  { label: 'Hindi (हिन्दी)', text: 'प्रत्येक क्षेत्र की कुल बिक्री और यूनिट्स दिखाएं' },
  { label: 'Hinglish', text: 'har category ki sabse zyada bikri dikhao' },
  { label: 'Tamil (தமிழ்)', text: 'மண்டலம் வாரியாக மொத்த வருவாய் காட்டு' },
];

export default function App() {
  const [language, setLanguage] = useState('auto');
  const [health, setHealth] = useState(null);
  const [tables, setTables] = useState([]);
  const [table, setTable] = useState('');
  const [tableColumns, setTableColumns] = useState([]);
  const [sampleRows, setSampleRows] = useState([]);
  const [rowCount, setRowCount] = useState(0);

  const [question, setQuestion] = useState('');
  const [querying, setQuerying] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [response, setResponse] = useState(null);
  const [viewMode, setViewMode] = useState('bar');
  const [error, setError] = useState(null);
  const [history, setHistory] = useState([]);
  const [copiedSql, setCopiedSql] = useState(false);
  const [traceOpen, setTraceOpen] = useState(true);
  const [isListening, setIsListening] = useState(false);
  const recognitionRef = useRef(null);

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        recognitionRef.current.stop();
      }
    };
  }, []);

  const toggleVoiceInput = () => {
    if (isListening && recognitionRef.current) {
      recognitionRef.current.stop();
      setIsListening(false);
      return;
    }

    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setError(
        'Voice input is not supported in this browser. Please use Chrome or Edge.'
      );
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = SPEECH_LOCALES[language] || 'en-IN';
    recognition.interimResults = true;
    recognition.continuous = false;

    const baseText = question.trim();
    recognition.onstart = () => {
      setError(null);
      setIsListening(true);
    };
    recognition.onresult = (event) => {
      let transcript = '';
      for (let i = 0; i < event.results.length; i += 1) {
        transcript += event.results[i][0].transcript;
      }
      const combined = baseText ? `${baseText} ${transcript.trim()}` : transcript.trim();
      setQuestion(combined);
    };
    recognition.onerror = (event) => {
      setIsListening(false);
      if (event.error !== 'aborted') {
        setError(`Voice recognition error: ${event.error}`);
      }
    };
    recognition.onend = () => {
      setIsListening(false);
    };

    recognitionRef.current = recognition;
    recognition.start();
  };

  const fetchStatus = useCallback(async () => {
    try {
      const [hRes, tRes] = await Promise.all([
        axios.get(`${API_BASE}/health`),
        axios.get(`${API_BASE}/tables`),
      ]);
      setHealth(hRes.data);
      const list = tRes.data.tables || [];
      setTables(list);
      if (!table && list.length > 0) {
        setTable(list[0].table);
        setTableColumns(list[0].columns || []);
        setRowCount(list[0].row_count || 0);
      }
    } catch {
      setHealth(null);
    }
  }, [table]);

  useEffect(() => {
    fetchStatus();
  }, [fetchStatus]);

  const applyTableResponse = (data) => {
    setTable(data.table);
    setTableColumns(data.columns || []);
    setSampleRows(data.sample_rows || []);
    setRowCount(data.row_count || 0);
    setError(null);
    fetchStatus();
  };

  const handleUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const formData = new FormData();
    formData.append('file', file);
    try {
      setUploading(true);
      const res = await axios.post(`${API_BASE}/upload`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      applyTableResponse(res.data);
    } catch (err) {
      setError('Failed to upload CSV: ' + (err.response?.data?.detail || err.message));
    } finally {
      setUploading(false);
    }
  };

  const handleLoadSample = async () => {
    try {
      setUploading(true);
      const res = await axios.post(`${API_BASE}/load-sample`);
      applyTableResponse(res.data);
    } catch (err) {
      setError('Failed to load sample dataset: ' + (err.response?.data?.detail || err.message));
    } finally {
      setUploading(false);
    }
  };

  const handleSelectExistingTable = (selectedName) => {
    setTable(selectedName);
    const found = tables.find((item) => item.table === selectedName);
    if (found) {
      setTableColumns(found.columns || []);
      setRowCount(found.row_count || 0);
      setSampleRows([]);
    }
  };

  const handleAsk = async (e) => {
    e.preventDefault();
    if (!question.trim() || !table) {
      setError('Please upload a CSV (or load the sample dataset) and enter a question.');
      return;
    }
    setQuerying(true);
    setError(null);
    try {
      const res = await axios.post(`${API_BASE}/query`, {
        question,
        language,
        table,
      });
      setResponse(res.data);
      setViewMode(res.data.chart_type || 'table');
      if (res.data.error) {
        setError(res.data.error);
      }
      setHistory((prev) =>
        [
          {
            question,
            language,
            detectedLanguage: res.data.detected_language,
            sql: res.data.sql,
            data: res.data.data,
            chart_type: res.data.chart_type,
            explanation: res.data.explanation,
            trace: res.data.trace || [],
            retries: res.data.retries || 0,
            error: res.data.error || '',
          },
          ...prev,
        ].slice(0, 15)
      );
    } catch (err) {
      setError('Query failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setQuerying(false);
    }
  };

  const copySql = () => {
    if (!response?.sql) return;
    navigator.clipboard.writeText(response.sql);
    setCopiedSql(true);
    setTimeout(() => setCopiedSql(false), 1800);
  };

  const dir = isRTL(language) ? 'rtl' : 'ltr';
  const resultColumns = response?.data?.length > 0 ? Object.keys(response.data[0]) : [];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col" dir={dir} data-dir={dir}>
      {/* Top Navbar */}
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur px-6 py-3.5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-xl bg-indigo-500/20 border border-indigo-400/30 text-indigo-400">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold tracking-tight text-white">{t('title', language)}</h1>
            <p className="text-xs text-slate-400">{t('subtitle', language)}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3" dir="ltr">
          {health ? (
            <div className="flex items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-300">
                <Database className="w-3.5 h-3.5" />
                {health.dialect?.toUpperCase()}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border ${
                  health.llm_ready
                    ? 'bg-indigo-500/10 border-indigo-500/30 text-indigo-300'
                    : 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                }`}
              >
                <Cpu className="w-3.5 h-3.5" />
                {health.llm_ready ? health.llm_model : 'Add API Key in .env'}
              </span>
            </div>
          ) : (
            <span className="text-xs px-2.5 py-1 rounded-full bg-rose-500/10 border border-rose-500/30 text-rose-300">
              Backend offline (:8000)
            </span>
          )}

          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="bg-slate-800 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          >
            {Object.entries(LANGUAGES).map(([code, info]) => (
              <option key={code} value={code}>
                {info.native} ({info.name})
              </option>
            ))}
          </select>
        </div>
      </header>

      {/* Main Grid */}
      <div className="flex-1 max-w-7xl w-full mx-auto p-4 md:p-6 grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Sidebar */}
        <aside className="lg:col-span-4 space-y-5">
          {/* Upload / Sample Card */}
          <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                <Upload className="w-4 h-4 text-indigo-400" />
                {t('uploadLabel', language)}
              </h2>
              <button
                type="button"
                onClick={handleLoadSample}
                disabled={uploading}
                className="text-xs px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/30 text-indigo-300 transition disabled:opacity-50"
              >
                {t('loadSample', language)}
              </button>
            </div>

            <label className="flex flex-col items-center justify-center border-2 border-dashed border-slate-700 hover:border-indigo-500/60 rounded-xl p-4 cursor-pointer transition bg-slate-950/50">
              <span className="text-xs text-slate-300 font-medium">
                {uploading ? 'Loading CSV into database...' : 'Click to choose a .csv file'}
              </span>
              <span className="text-[11px] text-slate-500 mt-1">
                Converted via pandas into queryable SQL table
              </span>
              <input type="file" accept=".csv" onChange={handleUpload} className="hidden" />
            </label>

            {tables.length > 0 && (
              <div>
                <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {t('activeTable', language)}
                </label>
                <select
                  value={table}
                  onChange={(e) => handleSelectExistingTable(e.target.value)}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white"
                >
                  {tables.map((tb) => (
                    <option key={tb.table} value={tb.table}>
                      {tb.table} ({tb.row_count} rows)
                    </option>
                  ))}
                </select>
              </div>
            )}

            {table && tableColumns.length > 0 && (
              <div className="space-y-2 pt-1">
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>Schema ({tableColumns.length} cols)</span>
                  {rowCount > 0 && <span>{rowCount} rows</span>}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {tableColumns.map((col) => (
                    <span
                      key={col.safe}
                      className="text-[11px] px-2 py-0.5 rounded-md bg-slate-800 border border-slate-700 text-slate-200"
                    >
                      {col.safe}{' '}
                      <span className="text-slate-400">({col.type})</span>
                    </span>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* Query History */}
          <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2 mb-3">
              <History className="w-4 h-4 text-indigo-400" />
              {t('history', language)}
            </h3>
            {history.length === 0 ? (
              <p className="text-xs text-slate-500">{t('noHistory', language)}</p>
            ) : (
              <ul className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {history.map((item, idx) => (
                  <li
                    key={idx}
                    onClick={() => {
                      setQuestion(item.question);
                      setResponse(item);
                      setViewMode(item.chart_type || 'table');
                      setError(item.error || null);
                    }}
                    className="p-2.5 rounded-xl border border-slate-800 bg-slate-950/50 hover:border-indigo-500/40 cursor-pointer transition"
                  >
                    <p className="text-xs font-medium text-slate-200 line-clamp-2">{item.question}</p>
                    <div className="flex items-center justify-between mt-1.5 text-[11px] text-slate-500">
                      <span>{item.detectedLanguage}</span>
                      {item.retries > 0 && (
                        <span className="text-amber-400">{item.retries} retry</span>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>

        {/* Main Workspace */}
        <main className="lg:col-span-8 space-y-5">
          {/* Question Box */}
          <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-4">
            <form onSubmit={handleAsk} className="space-y-3">
              <div className="flex flex-wrap gap-1.5">
                {EXAMPLE_PROMPTS.map((ex, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setQuestion(ex.text)}
                    className="text-[11px] px-2.5 py-1 rounded-full bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 transition"
                  >
                    {ex.label}
                  </button>
                ))}
              </div>

              <div className="relative">
                <textarea
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  rows={3}
                  placeholder={t('askPlaceholder', language)}
                  className={`w-full bg-slate-950 border rounded-xl p-3 pr-14 text-sm text-white placeholder-slate-500 focus:outline-none focus:ring-2 transition ${
                    isListening
                      ? 'border-rose-500 ring-2 ring-rose-500/40'
                      : 'border-slate-700 focus:ring-indigo-500'
                  }`}
                  dir={dir}
                />
                <button
                  type="button"
                  onClick={toggleVoiceInput}
                  title={
                    isListening
                      ? 'Stop listening'
                      : `Speak query (${SPEECH_LOCALES[language] || 'en-IN'})`
                  }
                  className={`absolute bottom-3 right-3 p-2.5 rounded-xl border transition ${
                    isListening
                      ? 'bg-rose-500/20 border-rose-500 text-rose-400 animate-pulse'
                      : 'bg-slate-800/90 hover:bg-indigo-600/20 border-slate-700 hover:border-indigo-500/60 text-slate-300 hover:text-indigo-300'
                  }`}
                >
                  {isListening ? (
                    <MicOff className="w-4 h-4" />
                  ) : (
                    <Mic className="w-4 h-4" />
                  )}
                </button>
              </div>
              {isListening && (
                <div className="flex items-center gap-2 text-xs text-rose-400">
                  <span className="w-2 h-2 rounded-full bg-rose-500 animate-ping" />
                  Listening in {SPEECH_LOCALES[language] || 'en-IN'}... speak now, then click{' '}
                  <strong>{t('askButton', language)}</strong>.
                </div>
              )}

              <div className="flex items-center justify-between gap-4">
                <button
                  type="submit"
                  disabled={querying || !table}
                  className="inline-flex items-center gap-2 bg-indigo-600 hover:bg-indigo-500 text-white px-5 py-2.5 rounded-xl text-sm font-medium transition disabled:opacity-50"
                >
                  {querying ? (
                    <>
                      <RefreshCw className="w-4 h-4 animate-spin" />
                      Running LangGraph Agent...
                    </>
                  ) : (
                    <>
                      <Sparkles className="w-4 h-4" />
                      {t('askButton', language)}
                    </>
                  )}
                </button>
                {!table && (
                  <span className="text-xs text-amber-400">
                    Upload a CSV or click &ldquo;{t('loadSample', language)}&rdquo; first
                  </span>
                )}
              </div>
            </form>

            {error && (
              <div className="flex items-start gap-2.5 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}
          </section>

          {/* Sample Rows Preview (before first query or when uploaded) */}
          {sampleRows.length > 0 && !response && (
            <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                {t('samplePreview', language)} ({table})
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      {tableColumns.map((col) => (
                        <th key={col.safe} className="py-2 px-3 font-medium">
                          {col.safe}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sampleRows.map((row, rIdx) => (
                      <tr key={rIdx} className="border-b border-slate-800/60 text-slate-200">
                        {row.map((cell, cIdx) => (
                          <td key={cIdx} className="py-2 px-3 whitespace-nowrap">
                            {String(cell)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* Results Section */}
          {response && (
            <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-5">
              {/* Insight Header */}
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wider text-indigo-400">
                      {t('explanation', language)}
                    </span>
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                      {t('detectedAs', language)}: {response.detected_language}
                    </span>
                    {response.retries > 0 && (
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300">
                        Self-corrected ({response.retries}x)
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-slate-100">{response.explanation}</p>
                </div>

                {/* View Mode Switcher */}
                <div className="flex items-center gap-1 bg-slate-950 p-1 rounded-xl border border-slate-800" dir="ltr">
                  {[
                    { id: 'bar', icon: BarChart3, label: t('chartTypeBar', language) },
                    { id: 'line', icon: LineIcon, label: t('chartTypeLine', language) },
                    { id: 'pie', icon: PieIcon, label: t('chartTypePie', language) },
                    { id: 'table', icon: TableIcon, label: t('chartTypeTable', language) },
                  ].map((mode) => {
                    const Icon = mode.icon;
                    return (
                      <button
                        key={mode.id}
                        type="button"
                        onClick={() => setViewMode(mode.id)}
                        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium transition ${
                          viewMode === mode.id
                            ? 'bg-indigo-600 text-white'
                            : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        <Icon className="w-3.5 h-3.5" />
                        {mode.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Visualization / Table */}
              {response.data && response.data.length > 0 ? (
                viewMode === 'table' ? (
                  <div className="overflow-x-auto rounded-xl border border-slate-800">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead className="bg-slate-950 text-slate-400">
                        <tr>
                          {resultColumns.map((col) => (
                            <th key={col} className="py-2.5 px-3 font-medium border-b border-slate-800">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {response.data.map((row, i) => (
                          <tr key={i} className="border-b border-slate-800/60 hover:bg-slate-800/30">
                            {resultColumns.map((col) => (
                              <td key={col} className="py-2 px-3 text-slate-200 whitespace-nowrap">
                                {String(row[col])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <ChartRenderer data={response.data} chartType={viewMode} />
                )
              ) : (
                <p className="text-xs text-slate-400">No rows returned.</p>
              )}

              {/* LangGraph Agent Trace */}
              {response.trace && response.trace.length > 0 && (
                <div className="border border-slate-800 rounded-xl bg-slate-950/60 overflow-hidden" dir="ltr">
                  <button
                    type="button"
                    onClick={() => setTraceOpen(!traceOpen)}
                    className="w-full px-4 py-2.5 flex items-center justify-between text-xs font-medium text-slate-300 hover:bg-slate-900/60"
                  >
                    <span className="flex items-center gap-2">
                      {traceOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                      {t('agentTrace', language)} ({response.trace.length} steps)
                    </span>
                  </button>
                  {traceOpen && (
                    <div className="px-4 pb-3 space-y-1.5 border-t border-slate-800/80 pt-2.5">
                      {response.trace.map((step, i) => (
                        <div key={i} className="flex items-start gap-2.5 text-xs">
                          {step.status === 'ok' && (
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                          )}
                          {step.status === 'retry' && (
                            <RefreshCw className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                          )}
                          {step.status === 'error' && (
                            <AlertTriangle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
                          )}
                          <span className="font-mono text-indigo-300 shrink-0">{step.node}</span>
                          <span className="text-slate-400">{step.detail}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Generated SQL Block */}
              {response.sql && (
                <div className="border border-slate-800 rounded-xl bg-slate-950 overflow-hidden" dir="ltr">
                  <div className="px-4 py-2 bg-slate-900/80 border-b border-slate-800 flex items-center justify-between">
                    <span className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
                      <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                      {t('generatedSql', language)}
                    </span>
                    <button
                      type="button"
                      onClick={copySql}
                      className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-white"
                    >
                      {copiedSql ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedSql ? 'Copied' : 'Copy'}
                    </button>
                  </div>
                  <pre className="p-3.5 text-xs text-emerald-300 overflow-x-auto font-mono">
                    {response.sql}
                  </pre>
                </div>
              )}
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
