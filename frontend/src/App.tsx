import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Copy,
  Cpu,
  FileDown,
  FileText,
  GitCompare,
  HelpCircle,
  LocateFixed,
  MinusCircle,
  Moon,
  RefreshCw,
  ScanSearch,
  Send,
  ShieldAlert,
  Sparkles,
  Sun,
  UserCheck,
} from 'lucide-react';
import { BriefApi } from './api';
import type { ProjectState, ReqStatus, RequirementItem, SampleProject } from './types';

type View = 'input' | 'workspace' | 'scope' | 'brief' | 'client';
type FilterKey = 'all' | 'confirmed' | 'missing' | 'unclear' | 'conflicts' | 'assumptions' | 'excluded';

const STATUS_STYLE: Record<ReqStatus, { label: string; badge: string }> = {
  confirmed: { label: 'Confirmed', badge: 'bg-green-50 text-green-700 border-green-200' },
  resolved: { label: 'Resolved', badge: 'bg-green-50 text-green-700 border-green-200' },
  unclear: { label: 'Unclear', badge: 'bg-amber-50 text-amber-700 border-amber-200' },
  missing: { label: 'Missing', badge: 'bg-red-50 text-red-700 border-red-200' },
  excluded: { label: 'Excluded', badge: 'bg-slate-100 text-slate-600 border-slate-300' },
  conflict: { label: 'Conflict', badge: 'bg-violet-50 text-violet-700 border-violet-200' },
  assumption: { label: 'Assumption', badge: 'bg-blue-50 text-blue-700 border-blue-200' },
  not_applicable: { label: 'N/A', badge: 'bg-slate-100 text-slate-500 border-slate-200' },
};

function StatusIcon({ status }: { status: ReqStatus }) {
  const cls = 'w-3.5 h-3.5 shrink-0';
  if (status === 'confirmed' || status === 'resolved') return <CheckCircle2 className={cls} />;
  if (status === 'unclear') return <AlertTriangle className={cls} />;
  if (status === 'missing') return <HelpCircle className={cls} />;
  if (status === 'conflict') return <AlertOctagon className={cls} />;
  if (status === 'assumption') return <ShieldAlert className={cls} />;
  return <MinusCircle className={cls} />;
}

export default function App() {
  const [view, setView] = useState<View>('input');
  const [dark, setDark] = useState(false);
  const [samples, setSamples] = useState<SampleProject[]>([]);
  const [aiReady, setAiReady] = useState<{ configured: boolean; model: string | null }>({
    configured: false,
    model: null,
  });

  const [inputMsg, setInputMsg] = useState('');
  const [state, setState] = useState<ProjectState | null>(null);
  const [filter, setFilter] = useState<FilterKey>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [answerDraft, setAnswerDraft] = useState('');
  const [answerSource, setAnswerSource] = useState<'confirmed_by_client' | 'developer_suggestion' | 'still_undecided'>(
    'confirmed_by_client'
  );
  const [scopeMsg, setScopeMsg] = useState('');
  const [editingSec, setEditingSec] = useState<{ key: string; title: string; content: string } | null>(null);
  const [reviewerName, setReviewerName] = useState('');
  const [reviewerComment, setReviewerComment] = useState('');

  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState<{ msg: string; type: 'info' | 'error' | 'ok' } | null>(null);
  const [showScoreModal, setShowScoreModal] = useState(false);

  const notify = (msg: string, type: 'info' | 'error' | 'ok' = 'info') => {
    setToast({ msg, type });
    window.setTimeout(() => setToast(null), 3200);
  };

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  useEffect(() => {
    BriefApi.samples()
      .then((d) => setSamples(d.samples))
      .catch(() => {});
    BriefApi.aiStatus()
      .then((d) => setAiReady({ configured: d.ai.gemini_configured, model: d.ai.model }))
      .catch(() => {});
  }, []);

  const handleAnalyse = async (customText?: string) => {
    const text = (customText ?? inputMsg).trim();
    if (!text) return notify('Please paste a client request first.', 'error');
    if (customText !== undefined) setInputMsg(customText);
    setLoading(true);
    try {
      const res = await BriefApi.analyse(text);
      setState(res.state);
      setFilter('all');
      setSelectedId(null);
      setView('workspace');
      notify('Analysis complete — every requirement is source-verified.', 'ok');
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Analysis failed.', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleClarify = async (action: 'answer' | 'skip' | 'ask_later' | 'not_applicable') => {
    if (!state || !state.questions.length) return;
    const q = state.questions[0];
    if (action === 'answer' && !answerDraft.trim()) return notify('Select an option or enter a reply.', 'error');
    setLoading(true);
    try {
      const res = await BriefApi.clarify({
        target_id: q.target_id,
        target_type: q.target_type,
        answer: action === 'answer' ? answerDraft.trim() : '',
        answer_source: answerSource,
        action,
        question_text: q.question,
      });
      setState(res.state);
      setAnswerDraft('');
      setAnswerSource('confirmed_by_client');
      notify(action === 'skip' ? 'Skipped — score unchanged.' : 'Brief and readiness score updated.', 'ok');
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Failed to save clarification.', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleScopeCheck = async () => {
    if (!scopeMsg.trim()) return notify('Paste a new client message to compare.', 'error');
    setLoading(true);
    try {
      const res = await BriefApi.checkScope(scopeMsg.trim());
      setState(res.state);
      notify('Scope comparison complete.', 'ok');
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Scope check failed.', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handlePdfExport = async () => {
    setLoading(true);
    try {
      const fname = await BriefApi.downloadPdf();
      notify(`Downloaded ${fname}`, 'ok');
    } catch (e) {
      notify(e instanceof Error ? e.message : 'PDF export failed.', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleRetryAi = async () => {
    setLoading(true);
    try {
      const res = await BriefApi.retryAi();
      setState(res.state);
      notify(
        res.state.analysis_meta.fallback_active
          ? res.state.analysis_meta.fallback_reason || 'Fallback mode remains active.'
          : `Re-analysed with Gemini Hybrid AI (${res.state.analysis_meta.model}).`,
        res.state.analysis_meta.fallback_active ? 'info' : 'ok'
      );
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Retry failed.', 'error');
    } finally {
      setLoading(false);
    }
  };

  const displayItems: RequirementItem[] = useMemo(() => {
    if (!state) return [];
    const activeConflicts = state.conflicts.filter((c) => !c.resolved);
    const conflictIds = new Set(activeConflicts.map((c) => c.id));
    const reqs = state.requirements.filter(
      (r) => r.status !== 'not_applicable' && !(r.conflict_id && conflictIds.has(r.conflict_id))
    );
    const miss = state.missing.filter((m) => m.status === 'missing' && !m.not_applicable);
    const asm = state.assumptions.filter((a) => a.status === 'assumption' && !a.not_applicable);
    return [...activeConflicts, ...reqs, ...miss, ...asm];
  }, [state]);

  const filteredItems = useMemo(() => {
    if (filter === 'all') return displayItems;
    if (filter === 'conflicts') return displayItems.filter((i) => i.status === 'conflict');
    if (filter === 'assumptions') return displayItems.filter((i) => i.status === 'assumption');
    return displayItems.filter((i) => i.status === filter);
  }, [displayItems, filter]);

  const highlightedNodes = useMemo(() => {
    if (!state) return null;
    const text = state.original_message;
    const prio: Record<string, number> = { conflict: 4, excluded: 3, unclear: 2, assumption: 2, confirmed: 1 };
    const raw: { start: number; end: number; status: ReqStatus; id: string }[] = [];
    for (const c of state.conflicts) {
      if (c.resolved) continue;
      for (const sp of c.source_spans || []) {
        raw.push({ start: sp.start, end: sp.end, status: 'conflict', id: c.id });
      }
    }
    for (const r of state.requirements) {
      if (r.conflict_id || r.start === null || r.end === null || r.end <= r.start) continue;
      raw.push({ start: r.start, end: r.end, status: r.status, id: r.id });
    }
    raw.sort((a, b) => a.start - b.start || (prio[b.status] || 0) - (prio[a.status] || 0));
    const clean: typeof raw = [];
    let cursor = 0;
    for (const sp of raw) {
      if (sp.start < cursor) continue;
      clean.push(sp);
      cursor = sp.end;
    }
    const out: React.ReactNode[] = [];
    let pos = 0;
    for (const sp of clean) {
      if (sp.start > pos) out.push(text.slice(pos, sp.start));
      const color =
        sp.status === 'confirmed'
          ? 'bg-green-100 border-b-2 border-green-600'
          : sp.status === 'unclear'
            ? 'bg-amber-100 border-b-2 border-amber-500'
            : sp.status === 'conflict'
              ? 'bg-violet-100 border-b-2 border-violet-600'
              : 'bg-slate-200 border-b-2 border-slate-500 line-through';
      out.push(
        <button
          key={`${sp.id}-${sp.start}`}
          type="button"
          onClick={() => {
            setSelectedId(sp.id);
            setFilter('all');
          }}
          className={`px-1 rounded text-left transition ${color} ${selectedId === sp.id ? 'ring-2 ring-emeraldBrand' : ''}`}
        >
          {text.slice(sp.start, sp.end)}
        </button>
      );
      pos = sp.end;
    }
    if (pos < text.length) out.push(text.slice(pos));
    return out;
  }, [state, selectedId]);

  const activeMeta = state?.analysis_meta;
  const isHybrid = activeMeta ? activeMeta.engine_mode === 'gemini_hybrid' && !activeMeta.fallback_active : aiReady.configured;

  return (
    <div className="min-h-screen bg-canvas dark:bg-[#0D1819] text-charcoal dark:text-slate-100">
      {/* Header */}
      <header className="sticky top-0 z-30 bg-white dark:bg-[#132224] border-b border-slate-200 dark:border-slate-700">
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <button type="button" onClick={() => setView('input')} className="flex items-center gap-2.5 text-left">
            <span className="w-8 h-8 rounded-lg bg-forest flex items-center justify-center text-mint font-extrabold">
              B
            </span>
            <div>
              <div className="font-heading font-extrabold leading-tight text-forest dark:text-white">BriefReady</div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400">by AI avengers</div>
            </div>
          </button>

          <nav className="flex items-center gap-1 overflow-x-auto text-sm font-medium">
            {(
              [
                ['input', 'New Brief', false],
                ['workspace', 'Workspace', !state],
                ['scope', 'Scope Review', !state],
                ['brief', 'Final Brief', !state],
                ['client', 'Client Review', !state],
              ] as [View, string, boolean][]
            ).map(([k, label, disabled]) => (
              <button
                key={k}
                type="button"
                disabled={disabled}
                onClick={() => setView(k)}
                className={`px-3 py-1.5 rounded-lg whitespace-nowrap transition ${
                  view === k
                    ? 'bg-emerald-50 text-emeraldBrand dark:bg-emerald-950 dark:text-mint font-semibold'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                } disabled:opacity-40`}
              >
                {label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2">
            <span
              className={`hidden md:inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full border ${
                isHybrid
                  ? 'bg-green-50 text-green-700 border-green-200'
                  : 'bg-amber-50 text-amber-700 border-amber-200'
              }`}
            >
              {isHybrid ? <Sparkles className="w-3.5 h-3.5" /> : <Cpu className="w-3.5 h-3.5" />}
              {isHybrid ? `Gemini Hybrid (${activeMeta?.model || aiReady.model || 'AI'})` : 'Rule Fallback Mode'}
            </span>
            <button
              type="button"
              onClick={() => setDark((d) => !d)}
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-700"
              aria-label="Toggle theme"
            >
              {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-[1440px] mx-auto px-4 sm:px-6 py-8">
        {/* INPUT VIEW */}
        {view === 'input' && (
          <div className="max-w-4xl mx-auto">
            <div className="text-center mb-7">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emeraldBrand border border-emerald-200 mb-3">
                <Sparkles className="w-3.5 h-3.5" /> Project Requirement Assistant
              </span>
              <h1 className="text-3xl sm:text-4xl font-extrabold text-forest dark:text-white mb-2">
                Turn unclear requests into clear project briefs.
              </h1>
              <p className="text-slate-600 dark:text-slate-300">
                Paste a client message. Discover what&apos;s confirmed, what&apos;s missing and what to ask next.
              </p>
            </div>

            <div className="bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl shadow-sm overflow-hidden">
              <div className="flex items-center justify-between px-4 py-2.5 bg-slate-50 dark:bg-slate-900/50 border-b border-slate-200 dark:border-slate-700 text-xs font-semibold">
                <span className="flex items-center gap-2">
                  <FileText className="w-4 h-4 text-emeraldBrand" /> Client Request
                </span>
                <span className="text-slate-500">{inputMsg.length.toLocaleString()} / 20,000</span>
              </div>
              <textarea
                value={inputMsg}
                onChange={(e) => setInputMsg(e.target.value)}
                rows={7}
                maxLength={20000}
                placeholder="Paste your client's WhatsApp message, email or project request here..."
                className="w-full p-5 bg-transparent text-base focus:outline-none resize-y"
              />
              <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 border-t border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/50">
                <span className="text-xs text-slate-500">
                  No login required. Hybrid Gemini AI + deterministic Python validator &amp; automatic fallback.
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setInputMsg('')}
                    className="px-3 py-2 rounded-lg text-sm text-slate-600 hover:bg-slate-200/60"
                  >
                    Clear
                  </button>
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => handleAnalyse()}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emeraldBrand hover:bg-forest text-white text-sm font-semibold transition disabled:opacity-50"
                  >
                    <ScanSearch className="w-4 h-4" />
                    {loading ? 'Analysing...' : 'Analyse Request'}
                  </button>
                </div>
              </div>
            </div>

            <div className="mt-8">
              <h2 className="text-sm font-bold text-slate-700 dark:text-slate-200 mb-3">
                Try a live sample scenario (runs through the real analysis engine)
              </h2>
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {samples.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => handleAnalyse(s.message)}
                    className="p-4 rounded-xl bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 hover:border-emeraldBrand text-left transition shadow-sm flex flex-col gap-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-sm">{s.title}</span>
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                        {s.badge}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500">{s.summary}</p>
                    <span className="mt-auto inline-flex items-center gap-1 text-xs font-semibold text-emeraldBrand">
                      Load &amp; analyse <ArrowRight className="w-3.5 h-3.5" />
                    </span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* WORKSPACE VIEW */}
        {view === 'workspace' && state && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emeraldBrand border border-emerald-200">
                  {state.project_type.label} · v{state.version}
                </span>
                <h2 className="text-2xl font-extrabold mt-1">Requirement Analysis Workspace</h2>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard?.writeText(state.client_questions_message);
                    notify('Top 5 client questions copied!', 'ok');
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-600 text-xs font-semibold"
                >
                  <Copy className="w-3.5 h-3.5" /> Copy Client Questions
                </button>
                <button
                  type="button"
                  onClick={() => setView('scope')}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-600 text-xs font-semibold"
                >
                  <GitCompare className="w-3.5 h-3.5" /> Scope Review
                </button>
                <button
                  type="button"
                  onClick={() => setView('brief')}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-emeraldBrand text-white text-xs font-semibold"
                >
                  Final Brief &amp; PDF
                </button>
              </div>
            </div>

            {/* AI / Fallback Banner */}
            <div
              className={`flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-xl border text-sm ${
                state.analysis_meta.fallback_active
                  ? 'bg-amber-50 border-amber-200 text-amber-900'
                  : 'bg-green-50 border-green-200 text-green-900'
              }`}
            >
              <div className="flex items-center gap-2">
                {state.analysis_meta.fallback_active ? <Cpu className="w-4 h-4" /> : <Sparkles className="w-4 h-4" />}
                <span>
                  <strong>
                    {state.analysis_meta.fallback_active
                      ? 'Python Rule-Based Fallback Mode:'
                      : `Gemini Hybrid AI Active (${state.analysis_meta.model}):`}
                  </strong>{' '}
                  {state.analysis_meta.fallback_active
                    ? state.analysis_meta.fallback_reason
                    : `${state.analysis_meta.validation_stats.verified_quotes} quotes verified verbatim.`}
                </span>
              </div>
              {state.analysis_meta.fallback_active && (
                <button
                  type="button"
                  disabled={loading}
                  onClick={handleRetryAi}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-white border border-amber-300 text-xs font-semibold text-amber-900"
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Retry with Gemini AI
                </button>
              )}
            </div>

            {state.readiness.has_critical_conflict && (
              <div className="flex items-center gap-2 px-4 py-3 rounded-xl bg-violet-50 border border-violet-200 text-violet-900 text-sm">
                <AlertOctagon className="w-4 h-4 shrink-0" />
                <span>
                  <strong>Critical Conflict:</strong> {state.readiness.conflict_warning}
                </span>
              </div>
            )}

            {/* Summary Strip */}
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
              {[
                ['Confirmed', state.summary.confirmed, 'text-green-700', 'confirmed' as FilterKey],
                ['Missing', state.summary.missing, 'text-red-700', 'missing' as FilterKey],
                ['Unclear', state.summary.unclear, 'text-amber-700', 'unclear' as FilterKey],
                ['Conflicts', state.summary.conflicts, 'text-violet-700', 'conflicts' as FilterKey],
              ].map(([label, val, cls, fk]) => (
                <button
                  key={label}
                  type="button"
                  onClick={() => setFilter(fk)}
                  className="p-4 rounded-xl bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 text-left"
                >
                  <div className="text-xs text-slate-500">{label}</div>
                  <div className={`text-2xl font-extrabold ${cls}`}>{val}</div>
                </button>
              ))}
              <button
                type="button"
                onClick={() => setShowScoreModal(true)}
                className="p-4 rounded-xl bg-white dark:bg-[#132224] border border-emeraldBrand/40 text-left col-span-2 md:col-span-1"
              >
                <div className="text-xs text-slate-500">Brief Readiness</div>
                <div className="text-2xl font-extrabold text-emeraldBrand">{state.readiness.score}/100</div>
                <div className="text-xs font-semibold text-slate-600 dark:text-slate-300 underline">
                  {state.readiness.band} · Why?
                </div>
              </button>
            </div>

            {/* 3-Column Layout */}
            <div className="grid lg:grid-cols-12 gap-4 items-start">
              {/* Left: Original Source */}
              <div className="lg:col-span-4 bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl p-4">
                <h3 className="font-bold text-sm mb-2">Original Client Request (Trace to Source)</h3>
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 text-sm leading-7 whitespace-pre-wrap">
                  {highlightedNodes}
                </div>
              </div>

              {/* Center: Requirements */}
              <div className="lg:col-span-5 bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl p-4 space-y-3">
                <div className="flex flex-wrap gap-1.5">
                  {(['all', 'confirmed', 'missing', 'unclear', 'conflicts', 'assumptions', 'excluded'] as FilterKey[]).map(
                    (fk) => (
                      <button
                        key={fk}
                        type="button"
                        onClick={() => setFilter(fk)}
                        className={`px-2.5 py-1 rounded-full text-xs font-semibold capitalize border ${
                          filter === fk
                            ? 'bg-forest text-white border-forest'
                            : 'bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-600'
                        }`}
                      >
                        {fk}
                      </button>
                    )
                  )}
                </div>

                <div className="space-y-2.5 max-h-[600px] overflow-y-auto pr-1">
                  {filteredItems.map((item) => {
                    const stStyle = STATUS_STYLE[item.status] || STATUS_STYLE.unclear;
                    return (
                      <div
                        key={item.id}
                        className={`p-3 rounded-xl border border-slate-200 dark:border-slate-700 space-y-1.5 ${
                          selectedId === item.id ? 'ring-2 ring-emeraldBrand' : ''
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span
                            className={`inline-flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-full border ${stStyle.badge}`}
                          >
                            <StatusIcon status={item.status} />
                            {stStyle.label}
                          </span>
                          <span className="text-[11px] text-slate-500">{item.category}</span>
                        </div>
                        <div className="font-bold text-sm">{item.requirement}</div>
                        <p className="text-xs text-slate-500">{item.explanation}</p>
                        <div className="text-xs italic bg-slate-50 dark:bg-slate-900/50 rounded-lg px-2.5 py-1.5">
                          {item.status === 'missing'
                            ? 'No information provided by the client.'
                            : item.source_quote
                              ? `"${item.source_quote}"`
                              : 'Unverified / implicit statement.'}
                        </div>
                        {typeof item.start === 'number' && (
                          <button
                            type="button"
                            onClick={() => setSelectedId(item.id)}
                            className="inline-flex items-center gap-1 text-xs font-semibold text-emeraldBrand"
                          >
                            <LocateFixed className="w-3.5 h-3.5" /> Trace to Source
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Right: Clarification Chatbot */}
              <div className="lg:col-span-3 bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="font-bold text-sm flex items-center gap-1.5">
                    <Bot className="w-4 h-4 text-emeraldBrand" /> Assistant
                  </h3>
                  <span className="text-xs font-semibold text-blue-700 bg-blue-50 px-2 py-0.5 rounded-full">
                    {state.questions.length} open
                  </span>
                </div>

                {state.questions.length > 0 ? (
                  <div className="space-y-3">
                    <p className="font-bold text-sm">{state.questions[0].question}</p>
                    <p className="text-xs text-slate-500 bg-slate-50 dark:bg-slate-900/50 p-2 rounded-lg border-l-2 border-blue-500">
                      <strong>Why it matters:</strong> {state.questions[0].why_it_matters}
                    </p>
                    <div className="space-y-1.5">
                      {state.questions[0].options.map((opt) => (
                        <button
                          key={opt}
                          type="button"
                          onClick={() => setAnswerDraft(opt)}
                          className={`w-full text-left text-xs px-3 py-2 rounded-lg border ${
                            answerDraft === opt
                              ? 'border-emeraldBrand bg-emerald-50 text-emeraldBrand font-semibold'
                              : 'border-slate-200 dark:border-slate-700'
                          }`}
                        >
                          {opt}
                        </button>
                      ))}
                    </div>
                    <input
                      value={answerDraft}
                      onChange={(e) => setAnswerDraft(e.target.value)}
                      placeholder="Or type custom reply..."
                      className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-600 bg-transparent"
                    />
                    <select
                      value={answerSource}
                      onChange={(e) => setAnswerSource(e.target.value as typeof answerSource)}
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900"
                    >
                      <option value="confirmed_by_client">Confirmed by client</option>
                      <option value="developer_suggestion">My suggestion (unconfirmed)</option>
                      <option value="still_undecided">Still undecided</option>
                    </select>
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => handleClarify('answer')}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emeraldBrand text-white text-xs font-semibold"
                    >
                      <Send className="w-3.5 h-3.5" /> Record Reply
                    </button>
                    <div className="flex justify-between text-xs text-slate-500">
                      <button type="button" onClick={() => handleClarify('skip')}>
                        Skip
                      </button>
                      <button type="button" onClick={() => handleClarify('ask_later')}>
                        Ask later
                      </button>
                      <button type="button" onClick={() => handleClarify('not_applicable')}>
                        Not applicable
                      </button>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">All prioritised questions answered! Open Final Brief to export PDF.</p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* SCOPE REVIEW VIEW */}
        {view === 'scope' && state && (
          <div className="max-w-4xl mx-auto space-y-5">
            <h2 className="text-2xl font-extrabold">Scope Change Review</h2>
            <div className="bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl p-4 space-y-3">
              <textarea
                value={scopeMsg}
                onChange={(e) => setScopeMsg(e.target.value)}
                rows={3}
                placeholder="Paste a new client message (e.g. Can you also add online ordering, customer login and a payment gateway?)"
                className="w-full p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-transparent text-sm"
              />
              <button
                type="button"
                disabled={loading}
                onClick={handleScopeCheck}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emeraldBrand text-white text-sm font-semibold"
              >
                <GitCompare className="w-4 h-4" /> Compare Against Scope
              </button>
            </div>

            {state.scope_checks.map((chk) => (
              <div
                key={chk.id}
                className="bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl p-5 space-y-3"
              >
                <h3 className="font-bold text-lg">{chk.headline}</h3>
                {chk.changes.map((ch) => (
                  <div key={ch.id} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold">{ch.classification_label}</span>
                      <span className="text-slate-500">{ch.action_status}</span>
                    </div>
                    <div className="grid sm:grid-cols-2 gap-2 text-xs">
                      <div className="p-2 rounded bg-slate-50 dark:bg-slate-900">
                        <strong>Original:</strong> {ch.original_scope}
                      </div>
                      <div className="p-2 rounded bg-slate-50 dark:bg-slate-900">
                        <strong>Proposed:</strong> {ch.proposed_change}
                      </div>
                    </div>
                    {ch.classification !== 'existing_requirement' && (
                      <div className="flex flex-wrap gap-2">
                        {(['request_confirmation', 'accept', 'future_phase', 'reject'] as const).map((act) => (
                          <button
                            key={act}
                            type="button"
                            onClick={async () => {
                              const res = await BriefApi.scopeAction(chk.id, ch.id, act);
                              setState(res.state);
                              notify('Scope decision saved.', 'ok');
                            }}
                            className="px-2.5 py-1 rounded-lg border text-xs font-semibold border-slate-300 dark:border-slate-600"
                          >
                            {act.replace('_', ' ')}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}

        {/* FINAL BRIEF & PDF VIEW */}
        {view === 'brief' && state && (
          <div className="max-w-4xl mx-auto space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-2xl font-extrabold">{state.brief.title}</h2>
                <span className="text-xs font-semibold text-amber-700 bg-amber-50 px-2.5 py-0.5 rounded-full border border-amber-200">
                  {state.brief.document_status} · v{state.brief.version} · Readiness {state.brief.readiness_score}/100
                </span>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setView('client')}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border text-xs font-semibold"
                >
                  <UserCheck className="w-4 h-4" /> Client Review
                </button>
                <button
                  type="button"
                  disabled={loading}
                  onClick={handlePdfExport}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emeraldBrand text-white text-xs font-semibold"
                >
                  <FileDown className="w-4 h-4" /> Export ReportLab PDF
                </button>
              </div>
            </div>

            {/* Confirmed-only checklist */}
            <div className="bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl p-5">
              <h3 className="font-bold mb-2">Confirmed-Only Project Checklist</h3>
              <div className="space-y-2">
                {state.checklist.map((c) => (
                  <label key={c.id} className="flex items-center gap-2 text-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={c.checked}
                      onChange={async (e) => {
                        const res = await BriefApi.updateRequirement('', {
                          checklist_task_id: c.id,
                          checked: e.target.checked,
                        });
                        setState(res.state);
                      }}
                    />
                    <span className={c.checked ? 'line-through text-slate-400' : ''}>{c.task}</span>
                  </label>
                ))}
              </div>
            </div>

            {/* 18 Sections */}
            <div className="space-y-3">
              {state.brief.sections.map((sec) => (
                <div
                  key={sec.key}
                  className="bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-xl p-4"
                >
                  <div className="flex items-center justify-between mb-1">
                    <h4 className="font-bold text-sm">
                      {String(sec.number).padStart(2, '0')}. {sec.title}
                    </h4>
                    <button
                      type="button"
                      onClick={() => setEditingSec({ key: sec.key, title: sec.title, content: sec.content })}
                      className="text-xs text-emeraldBrand font-semibold"
                    >
                      Edit
                    </button>
                  </div>
                  <p className={`text-sm whitespace-pre-wrap ${sec.is_tbc ? 'italic text-slate-400' : ''}`}>
                    {sec.content}
                  </p>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* CLIENT REVIEW MODE */}
        {view === 'client' && state && (
          <div className="max-w-3xl mx-auto space-y-5">
            <h2 className="text-2xl font-extrabold">Client Review &amp; Approval</h2>
            <p className="text-sm text-slate-600 dark:text-slate-300">
              Plain-language summary of confirmed deliverables, exclusions, open questions, and assumptions.
            </p>
            <div className="bg-white dark:bg-[#132224] border border-slate-200 dark:border-slate-700 rounded-2xl p-5 space-y-3">
              <input
                value={reviewerName}
                onChange={(e) => setReviewerName(e.target.value)}
                placeholder="Your name"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-600 bg-transparent text-sm"
              />
              <textarea
                value={reviewerComment}
                onChange={(e) => setReviewerComment(e.target.value)}
                placeholder="Optional feedback or change requests"
                rows={2}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-600 bg-transparent text-sm"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const res = await BriefApi.clientReview({
                        reviewer_name: reviewerName || 'Client',
                        decision: 'request_changes',
                        comment: reviewerComment,
                      });
                      setState(res.state);
                      notify('Change request recorded.', 'ok');
                    } catch (e) {
                      notify(e instanceof Error ? e.message : 'Error', 'error');
                    }
                  }}
                  className="px-4 py-2 rounded-lg border text-sm font-semibold"
                >
                  Request Changes
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const res = await BriefApi.clientReview({
                        reviewer_name: reviewerName || 'Client',
                        decision: 'approve',
                        comment: reviewerComment,
                      });
                      setState(res.state);
                      notify('Scope approval recorded!', 'ok');
                    } catch (e) {
                      notify(e instanceof Error ? e.message : 'Cannot approve yet', 'error');
                    }
                  }}
                  className="px-4 py-2 rounded-lg bg-emeraldBrand text-white text-sm font-semibold"
                >
                  Approve This Scope
                </button>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Edit Section Modal */}
      {editingSec && (
        <div className="fixed inset-0 z-50 bg-forest/50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-[#132224] rounded-2xl p-5 max-w-lg w-full space-y-3">
            <h3 className="font-bold">Edit: {editingSec.title}</h3>
            <textarea
              value={editingSec.content}
              onChange={(e) => setEditingSec({ ...editingSec, content: e.target.value })}
              rows={6}
              className="w-full p-3 rounded-lg border bg-transparent text-sm"
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setEditingSec(null)} className="px-3 py-1.5 text-sm">
                Cancel
              </button>
              <button
                type="button"
                onClick={async () => {
                  const res = await BriefApi.updateRequirement('', {
                    brief_section_key: editingSec.key,
                    content: editingSec.content,
                  });
                  setState(res.state);
                  setEditingSec(null);
                  notify('Section saved.', 'ok');
                }}
                className="px-4 py-1.5 rounded-lg bg-emeraldBrand text-white text-sm font-semibold"
              >
                Save
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Score Modal */}
      {showScoreModal && state && (
        <div className="fixed inset-0 z-50 bg-forest/50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-[#132224] rounded-2xl p-5 max-w-lg w-full space-y-3 max-h-[85vh] overflow-y-auto">
            <h3 className="font-bold">Brief Readiness Score Breakdown ({state.readiness.score}/100)</h3>
            {state.readiness.breakdown.map((b) => (
              <div key={b.key} className="text-xs border-b pb-2 border-slate-200 dark:border-slate-700">
                <div className="flex justify-between font-semibold">
                  <span>
                    {b.label} ({b.weight}%)
                  </span>
                  <span>{b.applicable ? `${b.percentage}%` : 'N/A'}</span>
                </div>
              </div>
            ))}
            <button
              type="button"
              onClick={() => setShowScoreModal(false)}
              className="px-4 py-1.5 rounded-lg bg-forest text-white text-xs font-semibold"
            >
              Close
            </button>
          </div>
        </div>
      )}

      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-xl text-white text-sm font-medium shadow-lg ${
            toast.type === 'error' ? 'bg-red-600' : toast.type === 'ok' ? 'bg-green-700' : 'bg-forest'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}
