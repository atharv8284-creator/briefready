/**
 * BriefReady Frontend Application Controller
 * Renders all user-provided strings via textContent / safe DOM nodes (no XSS).
 */
(function (window, document) {
  'use strict';

  const API = window.BriefAPI;
  const Store = window.BriefStore;
  const MAX_CHARS = 20000;
  const RING_CIRCUMFERENCE = 2 * Math.PI * 26;

  // Safe DOM element builder
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'className') node.className = v;
      else if (k === 'textContent') node.textContent = String(v);
      else if (k.startsWith('on') && typeof v === 'function') {
        node.addEventListener(k.slice(2).toLowerCase(), v);
      } else if (k === 'dataset' && typeof v === 'object') {
        for (const [dk, dv] of Object.entries(v)) {
          if (dv !== undefined && dv !== null) node.dataset[dk] = String(dv);
        }
      } else {
        node.setAttribute(k, v === true ? '' : String(v));
      }
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      if (child instanceof Node) node.appendChild(child);
      else node.appendChild(document.createTextNode(String(child)));
    }
    return node;
  }

  function lucideIcon(name) {
    return el('i', { 'data-lucide': name, 'aria-hidden': 'true' });
  }

  function refreshIcons() {
    if (window.lucide && typeof window.lucide.createIcons === 'function') {
      window.lucide.createIcons();
    }
  }

  function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    if (!container) return;
    const toast = el(
      'div',
      { className: `toast toast-${type}`, role: 'status' },
      lucideIcon(type === 'error' ? 'alert-circle' : type === 'success' ? 'check-circle-2' : 'info'),
      el('span', { textContent: message })
    );
    container.appendChild(toast);
    refreshIcons();
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transition = 'opacity 0.25s ease';
      setTimeout(() => toast.remove(), 260);
    }, 3200);
  }

  async function copyText(text, successMsg = 'Copied to clipboard.') {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        ta.remove();
      }
      showToast(successMsg, 'success');
    } catch (_err) {
      showToast('Could not copy automatically. Please select and copy manually.', 'error');
    }
  }

  // Status icon + text helpers (never rely on color alone!)
  const STATUS_META = {
    confirmed: { label: 'Confirmed', icon: 'check-circle-2', cls: 'badge-confirmed' },
    unclear: { label: 'Unclear', icon: 'alert-triangle', cls: 'badge-unclear' },
    missing: { label: 'Missing', icon: 'help-circle', cls: 'badge-missing' },
    excluded: { label: 'Excluded', icon: 'minus-circle', cls: 'badge-excluded' },
    conflict: { label: 'Conflict', icon: 'alert-octagon', cls: 'badge-conflict' },
    assumption: { label: 'Assumption', icon: 'shield-alert', cls: 'badge-assumption' },
    resolved: { label: 'Resolved', icon: 'check-circle-2', cls: 'badge-resolved' },
    not_applicable: { label: 'Not applicable', icon: 'slash', cls: 'badge-not_applicable' },
  };

  function makeStatusBadge(status, customLabel = null) {
    const meta = STATUS_META[status] || STATUS_META.unclear;
    return el(
      'span',
      { className: `status-badge ${meta.cls}` },
      lucideIcon(meta.icon),
      el('span', { textContent: customLabel || meta.label })
    );
  }

  // ==============================================================
  // Theme Handling
  // ==============================================================
  function applyTheme(theme) {
    const t = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', t);
    const icon = document.getElementById('themeIcon');
    if (icon) {
      icon.setAttribute('data-lucide', t === 'dark' ? 'sun' : 'moon');
    }
    const btn = document.getElementById('themeToggle');
    if (btn) {
      btn.setAttribute('aria-label', t === 'dark' ? 'Switch to light mode' : 'Switch to dark mode');
    }
    Store.setTheme(t);
    refreshIcons();
  }

  function updateHeaderAiPill(meta) {
    const pill = document.getElementById('headerAiPill');
    const txt = document.getElementById('headerAiPillText');
    if (!pill || !txt) return;
    const isHybrid = meta && meta.engine_mode === 'gemini_hybrid' && !meta.fallback_active;
    if (isHybrid) {
      pill.className = 'ai-status-pill ai-pill-hybrid';
      txt.textContent = `Gemini AI (${meta.model || 'hybrid'})`;
      pill.title = 'Hybrid Google Gemini AI + deterministic Python quote validation is active.';
    } else if (meta && meta.gemini_configured) {
      pill.className = 'ai-status-pill ai-pill-hybrid';
      txt.textContent = 'Gemini Ready';
      pill.title = 'GEMINI_API_KEY is configured on the backend.';
    } else {
      pill.className = 'ai-status-pill ai-pill-fallback';
      txt.textContent = 'Fallback Mode';
      pill.title = (meta && meta.fallback_reason) || 'Running deterministic Python rule-based engine.';
    }
  }

  function renderAiModeBanner(st) {
    const banner = document.getElementById('aiModeBanner');
    if (!banner || !st) return;
    const meta = st.analysis_meta || {};
    const isHybrid = meta.engine_mode === 'gemini_hybrid' && !meta.fallback_active;
    banner.classList.remove('hidden');
    banner.classList.toggle('is-hybrid', isHybrid);

    document.getElementById('aiModeTitle').textContent = isHybrid
      ? `Gemini Hybrid AI Active (${meta.model || 'gemini-4-hydrogen'}) + Python Validator`
      : 'Python Rule-Based Fallback Mode Active';
    document.getElementById('aiModeDetail').textContent = isHybrid
      ? 'Every AI-extracted quote is verified verbatim against the original client message by deterministic Python rules.'
      : (meta.fallback_reason || 'Gemini API is unavailable. Analysis completed using the deterministic Python rule-based engine.');

    const icon = document.getElementById('aiModeIcon');
    if (icon) icon.setAttribute('data-lucide', isHybrid ? 'sparkles' : 'cpu');

    const chips = document.getElementById('aiValidationChips');
    const vs = meta.validation_stats || {};
    const chipNodes = [];
    if (typeof vs.verified_quotes === 'number') {
      chipNodes.push(el('span', { className: 'tag-mini', textContent: `${vs.verified_quotes} quotes verified` }));
    }
    if (vs.flagged_unverified > 0) {
      chipNodes.push(el('span', { className: 'tag-mini tag-prio-high', textContent: `${vs.flagged_unverified} unverified blocked` }));
    }
    if (vs.python_overrides > 0) {
      chipNodes.push(el('span', { className: 'tag-mini', textContent: `${vs.python_overrides} Python guard override(s)` }));
    }
    chips.replaceChildren(...chipNodes);

    const retryBtn = document.getElementById('retryAiBtn');
    if (retryBtn) {
      retryBtn.classList.toggle('hidden', isHybrid && !vs.flagged_unverified);
    }
    updateHeaderAiPill(meta);
  }

  // ==============================================================
  // Navigation & Progress Steps
  // ==============================================================
  function switchView(viewName, stepOverride = null) {
    const hasState = Boolean(Store.state);
    if (['workspace', 'scope', 'brief', 'client'].includes(viewName) && !hasState) {
      showToast('Paste and analyse a client message first.', 'error');
      viewName = 'input';
    }

    Store.activeView = viewName;
    document.querySelectorAll('.view').forEach((v) => v.classList.remove('active'));
    const target = document.getElementById(`view-${viewName}`);
    if (target) target.classList.add('active');

    document.querySelectorAll('.nav-link').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.view === viewName);
    });

    // Update progress step bar
    const stepMap = {
      input: 'input',
      workspace: stepOverride || 'analyse',
      scope: 'review',
      brief: 'export',
      client: 'export',
    };
    const activeStep = stepMap[viewName] || 'input';
    const order = ['input', 'analyse', 'clarify', 'review', 'export'];
    const activeIdx = order.indexOf(activeStep);

    document.querySelectorAll('.step-item').forEach((btn) => {
      const s = btn.dataset.step;
      const idx = order.indexOf(s);
      btn.disabled = s !== 'input' && !hasState;
      btn.classList.toggle('active', s === activeStep);
      btn.classList.toggle('done', hasState && idx < activeIdx);
    });

    document.getElementById('navWorkspace').disabled = !hasState;
    document.getElementById('navScope').disabled = !hasState;
    document.getElementById('navBrief').disabled = !hasState;
    const navClient = document.getElementById('navClient');
    if (navClient) navClient.disabled = !hasState;

    if (viewName === 'workspace' && hasState) {
      renderWorkspace();
    } else if (viewName === 'scope' && hasState) {
      renderScopeResults();
    } else if (viewName === 'brief' && hasState) {
      renderBriefView();
    } else if (viewName === 'client' && hasState) {
      renderClientReview();
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
    refreshIcons();
  }

  function setMobilePanel(panelKey) {
    const grid = document.getElementById('workspaceGrid');
    if (grid) grid.dataset.activeMobile = panelKey;
    document.querySelectorAll('.mobile-tab').forEach((t) => {
      t.classList.toggle('active', t.dataset.mobilePanel === panelKey);
    });
  }

  // ==============================================================
  // Modals
  // ==============================================================
  function openModal(id) {
    const m = document.getElementById(id);
    if (!m) return;
    m.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    const focusable = m.querySelector('input:not([type=hidden]), textarea, select, button');
    if (focusable) focusable.focus();
    refreshIcons();
  }

  function closeModal(id) {
    const m = document.getElementById(id);
    if (!m) return;
    m.classList.add('hidden');
    document.body.style.overflow = '';
  }

  // ==============================================================
  // Input View Helpers
  // ==============================================================
  function updateCharCounter() {
    const ta = document.getElementById('clientMessageInput');
    const counter = document.getElementById('charCounter');
    if (!ta || !counter) return;
    const len = ta.value.length;
    counter.textContent = `${len.toLocaleString()} / ${MAX_CHARS.toLocaleString()}`;
  }

  function showInputError(msg) {
    const banner = document.getElementById('inputValidationBanner');
    const txt = document.getElementById('inputValidationText');
    if (!banner || !txt) return;
    if (!msg) {
      banner.classList.add('hidden');
      txt.textContent = '';
    } else {
      txt.textContent = msg;
      banner.classList.remove('hidden');
    }
    refreshIcons();
  }

  async function runAnalysis(messageText = null) {
    const ta = document.getElementById('clientMessageInput');
    const msg = messageText !== null ? messageText : (ta ? ta.value : '');
    if (ta && messageText !== null) {
      ta.value = msg;
      updateCharCounter();
    }

    if (!msg || !msg.trim()) {
      showInputError('Please paste a client message before analysing.');
      if (ta) ta.focus();
      return;
    }
    if (msg.trim().length < 5) {
      showInputError('Please provide a slightly more detailed project request (at least 5 characters).');
      return;
    }
    if (msg.length > MAX_CHARS) {
      showInputError(`Message exceeds the maximum of ${MAX_CHARS.toLocaleString()} characters.`);
      return;
    }

    showInputError('');
    const btn = document.getElementById('analyseBtn');
    const origHtml = btn.textContent;
    btn.disabled = true;
    btn.replaceChildren(lucideIcon('loader-2'), el('span', { textContent: 'Analysing...' }));
    refreshIcons();

    try {
      const data = await API.analyse(msg);
      Store.activeFilter = 'all';
      Store.selectedReqId = null;
      Store.selectedQuestionOption = '';
      Store.selectedQuestionSource = 'confirmed_by_client';
      Store.setState(data.state);
      switchView('workspace', 'analyse');
      showToast('Analysis complete. Every requirement is linked to its source.', 'success');
    } catch (err) {
      showInputError(err.message || 'Analysis failed. Please try again.');
      showToast(err.message || 'Analysis failed.', 'error');
    } finally {
      btn.disabled = false;
      btn.replaceChildren(lucideIcon('scan-search'), el('span', { textContent: origHtml || 'Analyse Request' }));
      refreshIcons();
    }
  }

  // ==============================================================
  // Workspace Rendering
  // ==============================================================
  function renderWorkspace() {
    const st = Store.state;
    if (!st) return;

    document.getElementById('wsProjectType').textContent = (st.project_type && st.project_type.label) || 'Project';
    document.getElementById('wsVersionBadge').textContent = `v${st.version || 1}`;

    // Summary stats
    const s = st.summary || {};
    document.getElementById('statConfirmed').textContent = s.confirmed ?? 0;
    document.getElementById('statMissing').textContent = s.missing ?? 0;
    document.getElementById('statUnclear').textContent = s.unclear ?? 0;
    document.getElementById('statConflicts').textContent = s.conflicts ?? 0;

    // Circular Readiness Ring
    const r = st.readiness || { score: 0, band: 'Needs clarification' };
    document.getElementById('statScore').textContent = r.score;
    document.getElementById('statScoreBand').textContent = r.band;
    const fg = document.getElementById('scoreRingFg');
    if (fg) {
      const offset = RING_CIRCUMFERENCE - (RING_CIRCUMFERENCE * Math.max(0, Math.min(100, r.score))) / 100;
      fg.style.strokeDashoffset = String(offset);
      fg.style.stroke = r.score >= 90 ? 'var(--confirmed)' : r.score >= 70 ? 'var(--primary)' : r.score >= 40 ? 'var(--unclear)' : 'var(--missing)';
    }

    // Critical conflict banner (always shown even if score is high!)
    renderAiModeBanner(st);
    const banner = document.getElementById('criticalConflictBanner');
    if (r.has_critical_conflict) {
      banner.classList.remove('hidden');
      document.getElementById('criticalConflictText').textContent = r.conflict_warning;
    } else {
      banner.classList.add('hidden');
    }

    renderHighlightedSource(st);
    renderRequirementCards(st);
    renderAssistant(st);
    refreshIcons();
  }

  // Build inline interactive highlight spans from exact [start, end] offsets
  function renderHighlightedSource(st) {
    const container = document.getElementById('highlightedSource');
    if (!container) return;
    container.replaceChildren();

    const text = st.original_message || '';
    const spans = [];

    // Priority order for overlapping highlights: conflict > excluded > unclear > confirmed
    const prioRank = { conflict: 4, excluded: 3, unclear: 2, confirmed: 1 };

    // Add conflict spans
    for (const conf of st.conflicts || []) {
      if (conf.resolved) continue;
      for (const sp of conf.source_spans || []) {
        if (typeof sp.start === 'number' && typeof sp.end === 'number' && sp.end > sp.start) {
          spans.push({ start: sp.start, end: sp.end, status: 'conflict', id: conf.id, label: conf.requirement });
        }
      }
    }

    // Add requirement spans
    for (const req of st.requirements || []) {
      if (req.conflict_id) continue;
      if (typeof req.start === 'number' && typeof req.end === 'number' && req.end > req.start && req.end <= text.length) {
        if (['confirmed', 'unclear', 'excluded', 'conflict'].includes(req.status)) {
          spans.push({ start: req.start, end: req.end, status: req.status, id: req.id, label: req.requirement });
        }
      }
    }

    // Resolve overlaps cleanly so every character renders once
    spans.sort((a, b) => a.start - b.start || (prioRank[b.status] - prioRank[a.status]) || ((b.end - b.start) - (a.end - a.start)));
    const nonOverlapping = [];
    let cursor = 0;
    for (const sp of spans) {
      if (sp.start < cursor) {
        // Keep higher-priority span if it completely wins
        const prev = nonOverlapping[nonOverlapping.length - 1];
        if (prev && prioRank[sp.status] > prioRank[prev.status] && sp.start >= prev.start && sp.end <= prev.end) {
          nonOverlapping.pop();
          nonOverlapping.push(sp);
          cursor = sp.end;
        }
        continue;
      }
      nonOverlapping.push(sp);
      cursor = sp.end;
    }

    let pos = 0;
    for (const sp of nonOverlapping) {
      if (sp.start > pos) {
        container.appendChild(document.createTextNode(text.slice(pos, sp.start)));
      }
      const mark = el(
        'button',
        {
          type: 'button',
          className: `src-hl src-hl-${sp.status}${Store.selectedReqId === sp.id ? ' active-pulse' : ''}`,
          title: `${(STATUS_META[sp.status] || {}).label || sp.status}: ${sp.label}`,
          dataset: { targetId: sp.id, spanStart: sp.start },
          onClick: () => jumpToRequirementCard(sp.id, sp.status),
        },
        text.slice(sp.start, sp.end)
      );
      container.appendChild(mark);
      pos = sp.end;
    }
    if (pos < text.length) {
      container.appendChild(document.createTextNode(text.slice(pos)));
    }

    // Unmatched segments box
    const unmatchedBox = document.getElementById('unmatchedBox');
    const unmatchedList = document.getElementById('unmatchedList');
    const unmatched = st.unmatched_segments || [];
    if (unmatched.length > 0) {
      unmatchedBox.classList.remove('hidden');
      unmatchedList.replaceChildren(
        ...unmatched.map((u) => el('div', { className: 'unmatched-chip', textContent: `"${u.quote}"` }))
      );
    } else {
      unmatchedBox.classList.add('hidden');
      unmatchedList.replaceChildren();
    }
  }

  function traceToSource(itemId, startOffset = null) {
    Store.selectedReqId = itemId;
    setMobilePanel('left');
    renderHighlightedSource(Store.state);
    renderRequirementCards(Store.state);

    const container = document.getElementById('highlightedSource');
    if (!container) return;
    let targetEl = null;
    if (startOffset !== null && startOffset !== undefined) {
      targetEl = container.querySelector(`[data-span-start="${startOffset}"]`);
    }
    if (!targetEl) {
      targetEl = container.querySelector(`[data-target-id="${CSS.escape(itemId)}"]`);
    }
    if (targetEl) {
      targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      targetEl.classList.add('active-pulse');
      targetEl.focus({ preventScroll: true });
      setTimeout(() => targetEl.classList.remove('active-pulse'), 2400);
    }
  }

  function jumpToRequirementCard(itemId, status) {
    if (Store.activeFilter !== 'all') {
      const targetFilter = status === 'conflict' ? 'conflicts' : status;
      if (Store.activeFilter !== targetFilter) {
        Store.activeFilter = 'all';
      }
    }
    Store.selectedReqId = itemId;
    setMobilePanel('center');
    renderRequirementCards(Store.state);
    refreshIcons();

    const card = document.querySelector(`.req-card[data-item-id="${CSS.escape(itemId)}"]`);
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  function getDisplayItems(st) {
    const items = [];
    // Active conflicts first
    for (const c of st.conflicts || []) {
      if (!c.resolved) items.push({ ...c, _kind: 'conflict' });
    }
    // Extracted / added requirements (skip raw entries already covered by an active conflict)
    for (const r of st.requirements || []) {
      if (r.conflict_id && (st.conflicts || []).some((c) => c.id === r.conflict_id && !c.resolved)) {
        continue;
      }
      if (r.status === 'not_applicable') continue;
      items.push({ ...r, _kind: 'requirement' });
    }
    // Open missing items
    for (const m of st.missing || []) {
      if (m.status === 'missing' && !m.not_applicable) {
        items.push({ ...m, _kind: 'missing' });
      }
    }
    // Unsupported assumptions
    for (const a of st.assumptions || []) {
      if (a.status === 'assumption' && !a.not_applicable) {
        items.push({ ...a, _kind: 'assumption' });
      }
    }
    return items;
  }

  function renderRequirementCards(st) {
    const listEl = document.getElementById('requirementList');
    if (!listEl) return;

    const allItems = getDisplayItems(st);
    const counts = {
      all: allItems.length,
      confirmed: allItems.filter((i) => i.status === 'confirmed').length,
      missing: allItems.filter((i) => i.status === 'missing').length,
      unclear: allItems.filter((i) => i.status === 'unclear').length,
      conflicts: allItems.filter((i) => i.status === 'conflict').length,
      assumptions: allItems.filter((i) => i.status === 'assumption').length,
      excluded: allItems.filter((i) => i.status === 'excluded').length,
    };

    document.getElementById('fcAll').textContent = counts.all;
    document.getElementById('fcConfirmed').textContent = counts.confirmed;
    document.getElementById('fcMissing').textContent = counts.missing;
    document.getElementById('fcUnclear').textContent = counts.unclear;
    document.getElementById('fcConflicts').textContent = counts.conflicts;
    const fcAssump = document.getElementById('fcAssumptions');
    if (fcAssump) fcAssump.textContent = counts.assumptions;
    document.getElementById('fcExcluded').textContent = counts.excluded;

    document.querySelectorAll('.filter-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.filter === Store.activeFilter);
    });

    const filtered = allItems.filter((item) => {
      if (Store.activeFilter === 'all') return true;
      if (Store.activeFilter === 'conflicts') return item.status === 'conflict';
      if (Store.activeFilter === 'assumptions') return item.status === 'assumption';
      return item.status === Store.activeFilter;
    });

    if (filtered.length === 0) {
      listEl.replaceChildren(
        el('div', { className: 'empty-state' }, el('p', { textContent: `No items in "${Store.activeFilter}" right now.` }))
      );
      return;
    }

    const cards = filtered.map((item) => buildRequirementCard(item));
    listEl.replaceChildren(...cards);
    refreshIcons();
  }

  function buildRequirementCard(item) {
    const isDevSuggestion = item.source_type === 'developer_suggestion' && !item.confirmed_by_user;
    const isSelected = Store.selectedReqId === item.id;

    // Source Quote / Traceability Box
    let sourceBlock;
    if (item.source_spans && item.source_spans.length >= 2) {
      sourceBlock = el(
        'div',
        { className: 'conflict-quotes-pair' },
        ...item.source_spans.map((sp) =>
          el(
            'button',
            {
              type: 'button',
              className: 'conflict-quote-btn',
              onClick: () => traceToSource(item.id, sp.start),
            },
            el('strong', { textContent: sp.label || 'Source quote' }),
            el('span', { textContent: `"${sp.quote}"` })
          )
        )
      );
    } else if (item.status === 'missing') {
      sourceBlock = el(
        'div',
        { className: 'req-quote-box' },
        el('span', { className: 'req-quote-label', textContent: 'Source' }),
        el('span', { className: 'req-quote-missing', textContent: 'No information provided by the client.' })
      );
    } else if (isDevSuggestion) {
      sourceBlock = el(
        'div',
        { className: 'req-quote-box' },
        el('span', { className: 'req-quote-label', textContent: 'Source' }),
        el('span', { className: 'req-quote-text', textContent: 'Developer suggestion — awaiting client confirmation.' })
      );
    } else if (item.source_type === 'clarification_answer') {
      sourceBlock = el(
        'div',
        { className: 'req-quote-box' },
        el('span', { className: 'req-quote-label', textContent: 'Follow-up Answer (Client Confirmed)' }),
        el('span', { className: 'req-quote-text', textContent: `"${item.source_quote}"` })
      );
    } else if (item.source_quote) {
      sourceBlock = el(
        'div',
        { className: 'req-quote-box' },
        el('span', { className: 'req-quote-label', textContent: 'Original Source Quote' }),
        el('span', { className: 'req-quote-text', textContent: `"${item.source_quote}"` })
      );
    } else {
      sourceBlock = null;
    }

    // Action buttons
    const actions = [];
    if (typeof item.start === 'number' && item.status !== 'missing') {
      actions.push(
        el(
          'button',
          {
            type: 'button',
            className: 'btn btn-ghost btn-xs',
            onClick: () => traceToSource(item.id, item.start),
          },
          lucideIcon('locate-fixed'),
          'Trace to Source'
        )
      );
    }

    actions.push(
      el(
        'button',
        {
          type: 'button',
          className: 'btn btn-ghost btn-xs',
          onClick: () => openEditReqModal(item),
        },
        lucideIcon('pencil'),
        'Edit'
      )
    );

    if (item.status !== 'confirmed' && item.status !== 'excluded') {
      actions.push(
        el(
          'button',
          {
            type: 'button',
            className: 'btn btn-ghost btn-xs',
            onClick: () => focusAssistantOnItem(item),
          },
          lucideIcon('message-circle-question'),
          'Ask Client'
        )
      );
    }

    if (item.status === 'unclear' || isDevSuggestion) {
      actions.push(
        el(
          'button',
          {
            type: 'button',
            className: 'btn btn-success-soft btn-xs',
            onClick: () => quickUpdateStatus(item.id, 'confirmed', true),
          },
          lucideIcon('check'),
          'Confirm'
        )
      );
    }
    if (item.status !== 'excluded' && item.status !== 'missing') {
      actions.push(
        el(
          'button',
          {
            type: 'button',
            className: 'btn btn-ghost btn-xs',
            onClick: () => quickUpdateStatus(item.id, 'excluded', true),
          },
          lucideIcon('minus-circle'),
          'Exclude'
        )
      );
    }

    const tags = [el('span', { className: 'tag-mini', textContent: item.category || 'General' })];
    if (item.priority) {
      tags.push(
        el('span', {
          className: `tag-mini tag-prio-${item.priority}`,
          textContent: item.priority,
        })
      );
    }
    if (isDevSuggestion) {
      tags.push(el('span', { className: 'tag-mini', textContent: 'Suggested' }));
    }

    return el(
      'article',
      {
        className: `req-card status-${item.status}${isSelected ? ' card-selected' : ''}`,
        dataset: { itemId: item.id },
      },
      el(
        'div',
        { className: 'req-card-top' },
        makeStatusBadge(item.status, isDevSuggestion && item.status === 'unclear' ? 'Suggested (Unconfirmed)' : null),
        el('div', { className: 'meta-tags' }, ...tags)
      ),
      el('h4', { className: 'req-title', textContent: item.requirement }),
      item.explanation ? el('p', { className: 'req-expl', textContent: item.explanation }) : null,
      sourceBlock,
      el('div', { className: 'req-actions' }, ...actions)
    );
  }

  async function quickUpdateStatus(id, status, confirmedByClient = true) {
    try {
      const data = await API.updateRequirement(id, { status, confirmed_by_client: confirmedByClient });
      Store.setState(data.state);
      renderWorkspace();
      showToast(`Updated status to ${status}.`, 'success');
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  function focusAssistantOnItem(item) {
    setMobilePanel('right');
    const st = Store.state;
    const qList = st.questions || [];
    const idx = qList.findIndex((q) => q.target_id === item.id);
    if (idx > 0) {
      // Temporarily hoist this question to the top of the UI queue
      const [found] = qList.splice(idx, 1);
      qList.unshift(found);
      renderAssistant(st);
    } else if (idx === -1) {
      // Open pre-filled copy modal for this specific item
      const qText = item.question || `Could you please confirm details for: ${item.requirement}?`;
      openClientMsgModal(`Hi! Could you please confirm:\n\n1. ${qText}\n\nThank you!`);
      return;
    }
    const card = document.getElementById('activeQuestionCard');
    if (card) card.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // ==============================================================
  // Assistant Chatbot Panel
  // ==============================================================
  function renderAssistant(st) {
    const card = document.getElementById('activeQuestionCard');
    const pill = document.getElementById('queueRemainingPill');
    const qs = st.questions || [];
    if (pill) pill.textContent = `${qs.length} open`;

    if (qs.length === 0) {
      card.replaceChildren(
        el(
          'div',
          { className: 'empty-state' },
          lucideIcon('check-circle-2'),
          el('h4', { textContent: 'All prioritised questions addressed!', style: 'margin: 8px 0 4px;' }),
          el('p', {
            className: 'muted small',
            textContent: 'Review your live project brief or copy any remaining notes for your client.',
          }),
          el(
            'button',
            {
              type: 'button',
              className: 'btn btn-primary btn-sm',
              style: 'margin-top: 12px;',
              onClick: () => switchView('brief'),
            },
            lucideIcon('file-check-2'),
            'Open Final Brief'
          )
        )
      );
    } else {
      const q = qs[0];
      const customInput = el('input', {
        type: 'text',
        id: 'assistantCustomInput',
        className: 'form-control',
        placeholder: 'Or type a custom answer...',
        value: Store.selectedQuestionOption || '',
      });

      const optionBtns = (q.options || []).map((opt) =>
        el(
          'button',
          {
            type: 'button',
            className: `q-option-btn${Store.selectedQuestionOption === opt ? ' selected' : ''}`,
            textContent: opt,
            onClick: () => {
              Store.selectedQuestionOption = opt;
              customInput.value = opt;
              card.querySelectorAll('.q-option-btn').forEach((b) => b.classList.toggle('selected', b.textContent === opt));
            },
          }
        )
      );

      customInput.addEventListener('input', () => {
        Store.selectedQuestionOption = customInput.value;
        card.querySelectorAll('.q-option-btn').forEach((b) => b.classList.toggle('selected', b.textContent === customInput.value));
      });

      const srcModes = [
        { key: 'confirmed_by_client', label: 'Confirmed by client' },
        { key: 'developer_suggestion', label: 'My suggestion' },
        { key: 'still_undecided', label: 'Still undecided' },
      ];
      const segWrap = el(
        'div',
        { className: 'source-segmented', role: 'group', 'aria-label': 'Answer source' },
        ...srcModes.map((m) =>
          el('button', {
            type: 'button',
            className: `src-seg-btn${Store.selectedQuestionSource === m.key ? ' active' : ''}`,
            textContent: m.label,
            onClick: () => {
              Store.selectedQuestionSource = m.key;
              segWrap.querySelectorAll('.src-seg-btn').forEach((b) => {
                b.classList.toggle('active', b.textContent === m.label);
              });
            },
          })
        )
      );

      card.replaceChildren(
        el(
          'div',
          { className: 'q-meta' },
          makeStatusBadge(q.status),
          el('span', { className: 'tag-mini', textContent: q.category || 'Scope' })
        ),
        el('p', { className: 'q-text', textContent: q.question }),
        el(
          'div',
          { className: 'q-why' },
          el('strong', { textContent: 'Why this question matters' }),
          el('span', { textContent: q.why_it_matters })
        ),
        el('div', { className: 'q-options' }, ...optionBtns),
        customInput,
        el(
          'div',
          { className: 'q-source-group' },
          el('span', { className: 'q-source-label', textContent: 'Who provided this answer?' }),
          segWrap
        ),
        el(
          'div',
          { className: 'q-primary-actions' },
          el(
            'button',
            {
              type: 'button',
              className: 'btn btn-primary btn-sm btn-block',
              onClick: () => submitClarification(q, 'answer', customInput.value),
            },
            lucideIcon('send'),
            'Record Reply'
          )
        ),
        el(
          'div',
          { className: 'q-secondary-actions' },
          el(
            'button',
            { type: 'button', className: 'btn btn-ghost btn-xs', onClick: () => submitClarification(q, 'skip', '') },
            'Skip for now'
          ),
          el(
            'button',
            { type: 'button', className: 'btn btn-ghost btn-xs', onClick: () => submitClarification(q, 'ask_later', '') },
            'Ask later'
          ),
          el(
            'button',
            { type: 'button', className: 'btn btn-ghost btn-xs', onClick: () => submitClarification(q, 'not_applicable', '') },
            'Not applicable'
          )
        )
      );
    }

    // Conversation History
    const historyEl = document.getElementById('conversationHistory');
    const histCount = document.getElementById('historyCount');
    const conv = st.conversation || [];
    histCount.textContent = `${conv.length} ${conv.length === 1 ? 'entry' : 'entries'}`;

    if (conv.length === 0) {
      historyEl.replaceChildren(
        el('p', { className: 'muted small', textContent: 'Answers you record will appear here with full source tracking.' })
      );
    } else {
      const srcLabelMap = {
        confirmed_by_client: { text: 'Confirmed by client', cls: 'badge-confirmed' },
        developer_suggestion: { text: 'Developer suggestion', cls: 'badge-unclear' },
        still_undecided: { text: 'Still undecided', cls: 'badge-excluded' },
      };
      historyEl.replaceChildren(
        ...conv.slice().reverse().map((msg) => {
          const sl = srcLabelMap[msg.answer_source] || srcLabelMap.still_undecided;
          return el(
            'div',
            { className: 'history-item' },
            el('div', { className: 'history-q', textContent: msg.question }),
            el('div', { className: 'history-a', textContent: msg.answer }),
            el(
              'div',
              { className: 'history-foot' },
              el('span', { className: `status-badge ${sl.cls}`, textContent: sl.text }),
              el(
                'button',
                {
                  type: 'button',
                  className: 'btn btn-ghost btn-xs',
                  onClick: () => openConvEditModal(msg),
                },
                lucideIcon('pencil'),
                'Edit'
              )
            )
          );
        })
      );
    }
    refreshIcons();
  }

  async function submitClarification(question, action, rawAnswer) {
    if (action === 'answer' && (!rawAnswer || !rawAnswer.trim())) {
      showToast('Select an option or type a custom reply first.', 'error');
      return;
    }
    try {
      const data = await API.clarify({
        target_id: question.target_id,
        target_type: question.target_type,
        answer: action === 'answer' ? rawAnswer.trim() : '',
        answer_source: Store.selectedQuestionSource,
        action,
        question_text: question.question,
      });
      Store.selectedQuestionOption = '';
      Store.selectedQuestionSource = 'confirmed_by_client';
      Store.setState(data.state);
      renderWorkspace();

      if (action === 'skip' || action === 'ask_later') {
        showToast('Saved for later — Readiness Score unchanged.', 'info');
      } else if (action === 'not_applicable') {
        showToast('Marked as not applicable.', 'success');
      } else {
        showToast('Clarification recorded. Brief & score updated.', 'success');
      }
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  // ==============================================================
  // Modals: Edit Requirement / Score Breakdown / Client Questions / Edit Brief / Edit Conversation
  // ==============================================================
  function openEditReqModal(item = null) {
    const isNew = !item;
    document.getElementById('reqModalTitle').textContent = isNew ? 'Add Requirement / Suggestion' : 'Edit Requirement';
    document.getElementById('reqModalId').value = isNew ? '__new__' : item.id;
    document.getElementById('reqModalText').value = isNew ? '' : (item.requirement || '');
    document.getElementById('reqModalCategory').value = isNew ? 'Feature' : (item.category || 'Feature');
    document.getElementById('reqModalPriority').value = isNew ? 'medium' : (item.priority || 'medium');
    document.getElementById('reqModalStatus').value = isNew ? 'unclear' : (item.status === 'conflict' ? 'unclear' : item.status || 'unclear');
    document.getElementById('reqModalSourceType').value = isNew ? 'developer_suggestion' : (item.confirmed_by_user ? 'confirmed_by_client' : 'developer_suggestion');
    document.getElementById('reqModalExplanation').value = isNew ? '' : (item.explanation || '');
    openModal('reqModal');
  }

  function openScoreModal() {
    const st = Store.state;
    if (!st || !st.readiness) return;
    const r = st.readiness;
    const body = document.getElementById('scoreModalBody');
    body.replaceChildren();

    body.appendChild(
      el(
        'div',
        { className: 'req-quote-box' },
        el('strong', { textContent: `Brief Readiness Score: ${r.score} / 100 — ${r.band}` }),
        el('span', {
          className: 'muted small',
          textContent: 'Measures requirement completeness across applicable weighted categories. Not an AI confidence metric or success guarantee.',
        })
      )
    );

    if (r.has_critical_conflict) {
      body.appendChild(
        el(
          'div',
          { className: 'critical-banner', style: 'margin-bottom: 0;' },
          lucideIcon('alert-octagon'),
          el('div', {}, el('strong', { textContent: 'Critical conflict warning' }), el('span', { textContent: r.conflict_warning }))
        )
      );
    }

    for (const row of r.breakdown || []) {
      const pctText = row.applicable ? `${row.percentage}% (${row.resolved_count}/${row.total_count})` : 'Not applicable';
      body.appendChild(
        el(
          'div',
          { className: 'score-breakdown-row' },
          el(
            'div',
            { className: 'sb-head' },
            el('span', { textContent: `${row.label} (${row.weight}%)` }),
            el('span', { textContent: pctText })
          ),
          row.applicable
            ? el('div', { className: 'sb-bar' }, el('div', { className: 'sb-fill', style: `width: ${row.percentage}%` }))
            : null,
          row.unresolved_items && row.unresolved_items.length > 0
            ? el('p', {
                className: 'muted xsmall',
                textContent: `Unresolved: ${row.unresolved_items.join(', ')}`,
              })
            : null
        )
      );
    }

    openModal('scoreModal');
  }

  function openClientMsgModal(overrideText = null) {
    const st = Store.state;
    const msg = overrideText || (st && st.client_questions_message) || '';
    document.getElementById('clientMsgTextarea').value = msg;
    openModal('clientMsgModal');
  }

  function openConvEditModal(entry) {
    document.getElementById('convEditTargetId').value = entry.target_id;
    document.getElementById('convEditTargetType').value = entry.target_type;
    document.getElementById('convEditQuestion').value = entry.question;
    document.getElementById('convEditQuestionDisplay').textContent = entry.question;
    document.getElementById('convEditAnswer').value = entry.answer;
    document.getElementById('convEditSource').value = entry.answer_source || 'confirmed_by_client';
    openModal('convEditModal');
  }

  function openBriefEditModal(section) {
    document.getElementById('briefEditKey').value = section.key;
    document.getElementById('briefEditLabel').textContent = `${section.number}. ${section.title}`;
    document.getElementById('briefEditTextarea').value = section.content;
    openModal('briefEditModal');
  }

  // ==============================================================
  // Scope Change Review
  // ==============================================================
  function renderScopeResults() {
    const container = document.getElementById('scopeResultsContainer');
    const st = Store.state;
    if (!container || !st) return;

    const checks = st.scope_checks || [];
    if (checks.length === 0) {
      container.replaceChildren(
        el(
          'div',
          { className: 'empty-state scope-check-block' },
          lucideIcon('git-compare'),
          el('p', {
            style: 'margin-top: 8px;',
            textContent: 'Paste a follow-up client message above to detect new features, modifications, removals, or previously excluded requests.',
          })
        )
      );
      refreshIcons();
      return;
    }

    const clsBadgeMap = {
      new_requirement: { label: 'New requirement', icon: 'plus-circle', cls: 'badge-info' },
      modified_requirement: { label: 'Modified requirement', icon: 'edit-3', cls: 'badge-unclear' },
      removed_requirement: { label: 'Removed requirement', icon: 'trash-2', cls: 'badge-missing' },
      previously_excluded: { label: 'Previously excluded', icon: 'alert-octagon', cls: 'badge-conflict' },
      existing_requirement: { label: 'Existing requirement', icon: 'check-circle-2', cls: 'badge-confirmed' },
      manual_review: { label: 'Needs manual review', icon: 'eye', cls: 'badge-excluded' },
    };

    const actionLabels = {
      pending: 'Awaiting decision',
      acknowledged: 'Already in scope',
      request_confirmation: 'Client confirmation requested',
      accept: 'Accepted into revised scope',
      future_phase: 'Saved for future phase',
      reject: 'Rejected',
    };

    container.replaceChildren(
      ...checks.map((chk) => {
        const sum = chk.summary || {};
        return el(
          'div',
          { className: 'scope-check-block' },
          el('div', { className: 'scope-headline', textContent: chk.headline }),
          el('p', { className: 'muted small', textContent: `Compared message: "${chk.new_message}"` }),
          el(
            'div',
            { className: 'scope-counts' },
            el('span', { className: 'status-badge badge-info', textContent: `${sum.new_requirement || 0} New` }),
            el('span', { className: 'status-badge badge-conflict', textContent: `${sum.previously_excluded || 0} Previously excluded` }),
            el('span', { className: 'status-badge badge-unclear', textContent: `${sum.modified_requirement || 0} Modified` }),
            el('span', { className: 'status-badge badge-missing', textContent: `${sum.removed_requirement || 0} Removed` }),
            el('span', { className: 'status-badge badge-confirmed', textContent: `${sum.existing_requirement || 0} Existing` }),
            el('span', { className: 'status-badge badge-excluded', textContent: `${sum.manual_review || 0} Manual review` })
          ),
          el(
            'div',
            { className: 'scope-change-grid' },
            ...(chk.changes || []).map((ch) => {
              const cm = clsBadgeMap[ch.classification] || clsBadgeMap.manual_review;
              return el(
                'div',
                { className: 'scope-change-card' },
                el(
                  'div',
                  { className: 'req-card-top' },
                  el('span', { className: `status-badge ${cm.cls}` }, lucideIcon(cm.icon), ch.classification_label || cm.label),
                  el('span', { className: 'tag-mini', textContent: actionLabels[ch.action_status] || ch.action_status })
                ),
                el(
                  'div',
                  { className: 'scope-compare-row' },
                  el('div', { className: 'compare-col' }, el('strong', { textContent: 'Original Scope' }), el('span', { textContent: ch.original_scope })),
                  el('div', { className: 'compare-col' }, el('strong', { textContent: 'Proposed Change' }), el('span', { textContent: ch.proposed_change }))
                ),
                el(
                  'div',
                  { className: 'impact-chips' },
                  ...(ch.impacts || []).map((imp) => el('span', { className: 'impact-chip', textContent: imp }))
                ),
                ch.classification !== 'existing_requirement'
                  ? el(
                      'div',
                      { className: 'scope-actions' },
                      el(
                        'button',
                        { type: 'button', className: 'btn btn-secondary btn-xs', onClick: () => runScopeAction(chk.id, ch.id, 'request_confirmation') },
                        'Request client confirmation'
                      ),
                      el(
                        'button',
                        { type: 'button', className: 'btn btn-success-soft btn-xs', onClick: () => runScopeAction(chk.id, ch.id, 'accept') },
                        'Accept into revised scope'
                      ),
                      el(
                        'button',
                        { type: 'button', className: 'btn btn-amber-soft btn-xs', onClick: () => runScopeAction(chk.id, ch.id, 'future_phase') },
                        'Keep for a future phase'
                      ),
                      el(
                        'button',
                        { type: 'button', className: 'btn btn-danger-soft btn-xs', onClick: () => runScopeAction(chk.id, ch.id, 'reject') },
                        'Reject change'
                      )
                    )
                  : null
              );
            })
          )
        );
      })
    );
    refreshIcons();
  }

  async function runScopeCheck() {
    const ta = document.getElementById('scopeMessageInput');
    const msg = ta ? ta.value.trim() : '';
    if (!msg) {
      showToast('Paste a new client message to compare.', 'error');
      return;
    }
    try {
      const data = await API.checkScope(msg);
      Store.setState(data.state);
      renderScopeResults();
      showToast('Scope comparison complete.', 'success');
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  async function runScopeAction(checkId, changeId, action) {
    try {
      const data = await API.scopeAction(checkId, changeId, action);
      Store.setState(data.state);
      renderScopeResults();
      showToast('Scope change decision recorded.', 'success');
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  // ==============================================================
  // Final Brief & Confirmed-Only Checklist
  // ==============================================================
  function renderBriefView() {
    const st = Store.state;
    if (!st || !st.brief) return;
    const brief = st.brief;

    // Toolbar & Document status badges
    const badges = [document.getElementById('briefToolbarStatus'), document.getElementById('docStatusBadge')];
    for (const b of badges) {
      if (!b) continue;
      b.textContent = brief.document_status;
      b.className = `doc-status-badge ${brief.document_status_key === 'approved' ? 'approved' : brief.document_status_key === 'conflict' ? 'conflict' : ''}`;
    }

    document.getElementById('docVersion').textContent = `v${brief.version}`;
    document.getElementById('docDate').textContent = brief.generated_at;
    document.getElementById('docReadiness').textContent = `${brief.readiness_score}/100`;
    document.getElementById('briefDocTitle').textContent = brief.title;
    document.getElementById('docOriginalQuote').textContent = st.original_message || '';

    // Approval bar
    const chk = document.getElementById('clientApprovalCheckbox');
    chk.checked = Boolean(st.client_approved);
    document.getElementById('approvalHeading').textContent = `Document status: ${brief.document_status}`;

    // Confirmed-only interactive checklist (separate from readiness score!)
    const checklist = st.checklist || [];
    const doneCount = checklist.filter((c) => c.checked).length;
    const totalCount = checklist.length;
    document.getElementById('checklistRatio').textContent = `${doneCount} / ${totalCount}`;
    document.getElementById('checklistProgressFill').style.width = totalCount > 0 ? `${Math.round((doneCount / totalCount) * 100)}%` : '0%';
    document.getElementById('checklistScoreRef').textContent = brief.readiness_score;

    const checklistEl = document.getElementById('interactiveChecklist');
    if (checklist.length === 0) {
      checklistEl.replaceChildren(
        el('p', { className: 'muted small', textContent: 'No confirmed deliverables yet. Clarify and confirm requirements in the Workspace.' })
      );
    } else {
      checklistEl.replaceChildren(
        ...checklist.map((item) => {
          const cb = el('input', {
            type: 'checkbox',
            checked: Boolean(item.checked),
            onChange: async () => {
              try {
                const data = await API.updateRequirement('', { checklist_task_id: item.id, checked: cb.checked });
                Store.setState(data.state);
                renderBriefView();
              } catch (err) {
                showToast(err.message, 'error');
              }
            },
          });
          return el(
            'label',
            { className: `check-item${item.checked ? ' checked' : ''}` },
            cb,
            el(
              'div',
              {},
              el('span', { className: 'check-task', textContent: item.task }),
              item.source_quote ? el('span', { className: 'check-src', textContent: `Source: "${item.source_quote}"` }) : null
            )
          );
        })
      );
    }

    // All 18 brief sections
    const secContainer = document.getElementById('briefSectionsContainer');
    secContainer.replaceChildren(
      ...(brief.sections || []).map((sec) =>
        el(
          'section',
          { className: 'doc-section' },
          el(
            'div',
            { className: 'doc-section-head' },
            el(
              'div',
              { className: 'doc-section-title' },
              el('span', { className: 'doc-sec-num', textContent: String(sec.number).padStart(2, '0') }),
              el('span', { textContent: sec.title }),
              sec.edited ? el('span', { className: 'tag-mini', textContent: 'Edited' }) : null
            ),
            el(
              'div',
              { className: 'doc-section-actions no-print' },
              el(
                'button',
                {
                  type: 'button',
                  className: 'btn btn-ghost btn-xs',
                  onClick: () => copyText(`${sec.title}\n${sec.content}`, `Copied "${sec.title}".`),
                },
                lucideIcon('copy'),
                'Copy'
              ),
              el(
                'button',
                {
                  type: 'button',
                  className: 'btn btn-ghost btn-xs',
                  onClick: () => openBriefEditModal(sec),
                },
                lucideIcon('pencil'),
                'Edit'
              )
            )
          ),
          el('div', {
            className: `doc-section-content${sec.is_tbc ? ' is-tbc' : ''}`,
            textContent: sec.content,
          })
        )
      )
    );
    refreshIcons();
  }

  function buildFullBriefText(st) {
    const b = st.brief;
    const lines = [
      `${b.title} (v${b.version})`,
      `Status: ${b.document_status}`,
      `Brief Readiness Score: ${b.readiness_score}/100`,
      `Generated: ${b.generated_at}`,
      '='.repeat(50),
      '',
    ];
    for (const sec of b.sections || []) {
      lines.push(`${sec.number}. ${sec.title}`);
      lines.push(sec.content);
      lines.push('');
    }
    lines.push('Original Client Request:');
    lines.push(st.original_message || '');
    return lines.join('\n');
  }

  // ==============================================================
  // Client-Friendly Review & Approval Mode
  // ==============================================================
  function renderClientReview() {
    const st = Store.state;
    if (!st || !st.brief) return;
    const brief = st.brief;

    const badge = document.getElementById('clientReviewStatusBadge');
    badge.textContent = brief.document_status;
    badge.className = `doc-status-badge ${brief.document_status_key === 'approved' ? 'approved' : brief.document_status_key === 'conflict' ? 'conflict' : ''}`;

    const activeConflicts = (st.conflicts || []).filter((c) => !c.resolved);
    const conflictAlert = document.getElementById('clientConflictAlert');
    const approveBtn = document.getElementById('clientApproveScopeBtn');
    if (activeConflicts.length > 0) {
      conflictAlert.classList.remove('hidden');
      document.getElementById('clientConflictAlertText').textContent =
        `${activeConflicts.length} conflicting requirement(s) still need clarification. Click "Request Changes" or resolve them in the Workspace before approving.`;
      approveBtn.disabled = true;
    } else {
      conflictAlert.classList.add('hidden');
      approveBtn.disabled = false;
    }

    const secMap = {};
    for (const s of brief.sections || []) secMap[s.key] = s;

    document.getElementById('clientSnapshotGrid').replaceChildren(
      el('div', { className: 'snapshot-box' }, el('div', { className: 'snapshot-label', textContent: 'Project' }), el('div', { className: 'snapshot-value', textContent: brief.title })),
      el('div', { className: 'snapshot-box' }, el('div', { className: 'snapshot-label', textContent: 'Version' }), el('div', { className: 'snapshot-value', textContent: `v${brief.version}` })),
      el('div', { className: 'snapshot-box' }, el('div', { className: 'snapshot-label', textContent: 'Budget' }), el('div', { className: 'snapshot-value', textContent: (secMap.budget && secMap.budget.content) || 'To be confirmed' })),
      el('div', { className: 'snapshot-box' }, el('div', { className: 'snapshot-label', textContent: 'Timeline' }), el('div', { className: 'snapshot-value', textContent: (secMap.timeline && secMap.timeline.content) || 'To be confirmed' }))
    );

    const fillList = (id, items, emptyText) => {
      const ul = document.getElementById(id);
      if (!ul) return;
      if (!items.length) {
        ul.replaceChildren(el('li', { className: 'muted', textContent: emptyText }));
      } else {
        ul.replaceChildren(...items.map((txt) => el('li', { textContent: txt })));
      }
    };

    const confirmedReqs = (st.requirements || [])
      .filter((r) => r.status === 'confirmed' && !r.conflict_id && !(r.source_type === 'developer_suggestion' && !r.confirmed_by_user))
      .map((r) => r.requirement);
    const excludedReqs = (st.requirements || [])
      .filter((r) => r.status === 'excluded' && !r.conflict_id)
      .map((r) => r.requirement);
    const openItems = [
      ...activeConflicts.map((c) => `Conflict: ${c.question || c.requirement}`),
      ...(st.questions || []).slice(0, 6).map((q) => q.question),
    ];
    const uniqueOpen = [...new Set(openItems)];
    const assumpItems = (st.assumptions || [])
      .filter((a) => a.status === 'assumption' && !a.not_applicable)
      .map((a) => `${a.requirement} — ${a.explanation}`);

    fillList('clientIncludedList', confirmedReqs, 'No deliverables have been confirmed yet.');
    fillList('clientExcludedList', excludedReqs, 'No explicit exclusions listed.');
    fillList('clientOpenList', uniqueOpen, 'Everything looks clear — no open questions remain!');
    fillList('clientAssumptionsList', assumpItems, 'No unverified assumptions flagged.');

    const histEl = document.getElementById('clientReviewHistory');
    const reviews = st.client_reviews || [];
    if (reviews.length === 0) {
      histEl.replaceChildren();
    } else {
      histEl.replaceChildren(
        ...reviews.map((rev) =>
          el(
            'div',
            { className: 'review-entry' },
            el('strong', { textContent: `${rev.reviewer_name} — ${rev.decision === 'approve' ? 'Approved Scope' : 'Requested Changes'} ` }),
            el('span', { className: 'muted xsmall', textContent: `(${rev.timestamp})` }),
            rev.comment ? el('p', { style: 'margin-top: 4px;', textContent: rev.comment }) : null
          )
        )
      );
    }
    refreshIcons();
  }

  async function submitClientReview(decision) {
    const nameInput = document.getElementById('reviewerNameInput');
    const commentInput = document.getElementById('reviewerCommentInput');
    const name = nameInput.value.trim();
    if (!name) {
      showToast('Please enter your name to record this review.', 'error');
      nameInput.focus();
      return;
    }
    try {
      const data = await API.clientReview({
        reviewer_name: name,
        decision,
        comment: commentInput.value.trim(),
      });
      Store.setState(data.state);
      commentInput.value = '';
      renderClientReview();
      showToast(
        decision === 'approve'
          ? 'Scope approval recorded in the project brief!'
          : 'Change request saved to the revision history.',
        'success'
      );
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  async function retryWithAi() {
    const btn = document.getElementById('retryAiBtn');
    if (btn) {
      btn.disabled = true;
      btn.replaceChildren(lucideIcon('loader-2'), el('span', { textContent: 'Retrying AI...' }));
      refreshIcons();
    }
    try {
      const data = await API.retryAi();
      Store.setState(data.state);
      renderWorkspace();
      const meta = data.analysis_meta || {};
      if (meta.fallback_active) {
        showToast(meta.fallback_reason || 'Still in Python fallback mode.', 'info');
      } else {
        showToast(`Re-analysed with Gemini Hybrid AI (${meta.model}).`, 'success');
      }
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.replaceChildren(lucideIcon('refresh-cw'), el('span', { textContent: 'Retry with Gemini AI' }));
        refreshIcons();
      }
    }
  }

  // ==============================================================
  // Event Wiring & Initialization
  // ==============================================================
  function wireEvents() {
    // Theme toggle
    document.getElementById('themeToggle').addEventListener('click', () => {
      const current = document.documentElement.getAttribute('data-theme');
      applyTheme(current === 'dark' ? 'light' : 'dark');
    });

    // Brand home button
    document.getElementById('brandHomeBtn').addEventListener('click', () => switchView('input'));

    // Top nav
    document.querySelectorAll('.nav-link').forEach((btn) => {
      btn.addEventListener('click', () => switchView(btn.dataset.view));
    });

    // Progress bar steps
    document.querySelectorAll('.step-item').forEach((btn) => {
      btn.addEventListener('click', () => {
        const s = btn.dataset.step;
        if (s === 'input') switchView('input');
        else if (s === 'analyse') switchView('workspace', 'analyse');
        else if (s === 'clarify') {
          switchView('workspace', 'clarify');
          setMobilePanel('right');
        } else if (s === 'review') switchView('scope');
        else if (s === 'export') switchView('brief');
      });
    });

    // Input workspace controls
    const ta = document.getElementById('clientMessageInput');
    ta.addEventListener('input', () => {
      updateCharCounter();
      showInputError('');
    });
    document.getElementById('clearBtn').addEventListener('click', async () => {
      ta.value = '';
      updateCharCounter();
      showInputError('');
      Store.clearSnapshot();
      try {
        await API.reset();
        Store.setState(null);
      } catch (_e) { /* ignore */ }
      switchView('input');
      ta.focus();
    });
    document.getElementById('pasteBtn').addEventListener('click', async () => {
      try {
        const txt = await navigator.clipboard.readText();
        if (txt) {
          ta.value = txt.slice(0, MAX_CHARS);
          updateCharCounter();
          showInputError('');
          showToast('Message pasted.', 'success');
        }
      } catch (_e) {
        showToast('Clipboard access blocked. Please press Ctrl+V inside the text area.', 'info');
        ta.focus();
      }
    });
    document.getElementById('analyseBtn').addEventListener('click', () => runAnalysis());

    // Opt-in sessionStorage persistence toggle
    const persistToggle = document.getElementById('sessionStorageToggle');
    persistToggle.checked = Store.persistEnabled;
    persistToggle.addEventListener('change', () => {
      Store.setPersistEnabled(persistToggle.checked);
      showToast(
        persistToggle.checked
          ? 'Draft will stay saved in this browser tab on refresh.'
          : 'Browser session persistence turned off.',
        'info'
      );
    });

    // Sample project cards + "Try a Sample Project" button
    const sampleCards = Array.from(document.querySelectorAll('.sample-card'));
    let sampleCycle = 0;
    document.getElementById('trySampleBtn').addEventListener('click', () => {
      if (sampleCards.length === 0) return;
      const card = sampleCards[sampleCycle % sampleCards.length];
      sampleCycle += 1;
      ta.value = card.dataset.sampleMessage || '';
      updateCharCounter();
      showInputError('');
      ta.scrollIntoView({ behavior: 'smooth', block: 'center' });
      showToast(`Loaded "${card.querySelector('.sample-title').textContent}". Click Analyse Request!`, 'info');
    });
    sampleCards.forEach((card) => {
      card.addEventListener('click', () => {
        const msg = card.dataset.sampleMessage || '';
        runAnalysis(msg);
      });
    });

    // Workspace header & actions
    document.getElementById('wsCopyQuestionsBtn').addEventListener('click', () => openClientMsgModal());
    document.getElementById('copyClientQsSideBtn').addEventListener('click', () => openClientMsgModal());
    document.getElementById('wsScopeReviewBtn').addEventListener('click', () => switchView('scope'));
    document.getElementById('wsOpenBriefBtn').addEventListener('click', () => switchView('brief'));
    document.getElementById('editOriginalBtn').addEventListener('click', () => switchView('input'));
    document.getElementById('addReqBtn').addEventListener('click', () => openEditReqModal(null));
    document.getElementById('whyScoreBtn').addEventListener('click', () => openScoreModal());
    document.getElementById('jumpConflictsBtn').addEventListener('click', () => {
      Store.activeFilter = 'conflicts';
      setMobilePanel('center');
      renderRequirementCards(Store.state);
    });

    // Summary card filter jumps
    document.querySelectorAll('[data-filter-jump]').forEach((btn) => {
      btn.addEventListener('click', () => {
        Store.activeFilter = btn.dataset.filterJump;
        setMobilePanel('center');
        renderRequirementCards(Store.state);
      });
    });

    // Filter pills
    document.querySelectorAll('.filter-pill').forEach((pill) => {
      pill.addEventListener('click', () => {
        Store.activeFilter = pill.dataset.filter;
        renderRequirementCards(Store.state);
      });
    });

    // Mobile panel tabs
    document.querySelectorAll('.mobile-tab').forEach((tab) => {
      tab.addEventListener('click', () => setMobilePanel(tab.dataset.mobilePanel));
    });

    // Scope Change Review
    document.getElementById('backToWorkspaceFromScope').addEventListener('click', () => switchView('workspace'));
    document.getElementById('fillScopeExampleBtn').addEventListener('click', () => {
      document.getElementById('scopeMessageInput').value =
        'Can you also add online ordering, customer login and a payment gateway?';
    });
    document.getElementById('checkScopeBtn').addEventListener('click', runScopeCheck);

    // Brief & Export controls
    document.getElementById('openClientReviewBtn').addEventListener('click', () => switchView('client'));
    document.getElementById('backFromClientReviewBtn').addEventListener('click', () => switchView('brief'));
    document.getElementById('clientReviewForm').addEventListener('submit', (e) => {
      e.preventDefault();
      submitClientReview('approve');
    });
    document.getElementById('clientRequestChangesBtn').addEventListener('click', () => submitClientReview('request_changes'));
    document.getElementById('retryAiBtn').addEventListener('click', retryWithAi);

    document.getElementById('backToClarifyFromBrief').addEventListener('click', () => {
      switchView('workspace', 'clarify');
      setMobilePanel('right');
    });
    document.getElementById('copyFullBriefBtn').addEventListener('click', () => {
      if (Store.state) copyText(buildFullBriefText(Store.state), 'Complete project brief copied.');
    });
    document.getElementById('printBriefBtn').addEventListener('click', () => window.print());
    document.getElementById('downloadPdfBtn').addEventListener('click', async () => {
      const btn = document.getElementById('downloadPdfBtn');
      btn.disabled = true;
      btn.replaceChildren(lucideIcon('loader-2'), el('span', { textContent: 'Generating PDF...' }));
      refreshIcons();
      try {
        const fname = await API.exportPdf();
        showToast(`Downloaded ${fname}`, 'success');
      } catch (err) {
        showToast(err.message || 'PDF generation failed.', 'error');
      } finally {
        btn.disabled = false;
        btn.replaceChildren(lucideIcon('file-down'), el('span', { textContent: 'Download PDF' }));
        refreshIcons();
      }
    });
    document.getElementById('clientApprovalCheckbox').addEventListener('change', async (e) => {
      try {
        const data = await API.updateRequirement('', { client_approved: e.target.checked });
        Store.setState(data.state);
        renderBriefView();
        showToast(e.target.checked ? 'Client approval status updated.' : 'Reverted to draft status.', 'info');
      } catch (err) {
        showToast(err.message, 'error');
      }
    });

    // How it works CTA
    document.getElementById('howStartBtn').addEventListener('click', () => switchView('input'));

    // Modal close triggers
    document.querySelectorAll('[data-close-modal]').forEach((elNode) => {
      elNode.addEventListener('click', () => closeModal(elNode.dataset.closeModal));
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        document.querySelectorAll('.modal:not(.hidden)').forEach((m) => closeModal(m.id));
      }
    });

    // Copy client message confirm
    document.getElementById('copyClientMsgConfirmBtn').addEventListener('click', () => {
      const txt = document.getElementById('clientMsgTextarea').value;
      copyText(txt, 'Client questions message copied!');
    });

    // Edit/Add Requirement form submit
    document.getElementById('reqModalForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const id = document.getElementById('reqModalId').value;
      const sourceType = document.getElementById('reqModalSourceType').value;
      const updates = {
        requirement: document.getElementById('reqModalText').value.trim(),
        category: document.getElementById('reqModalCategory').value,
        priority: document.getElementById('reqModalPriority').value,
        status: document.getElementById('reqModalStatus').value,
        source_type: sourceType,
        confirmed_by_client: sourceType === 'confirmed_by_client',
        explanation: document.getElementById('reqModalExplanation').value.trim(),
      };
      try {
        const data = await API.updateRequirement(id, updates);
        Store.setState(data.state);
        closeModal('reqModal');
        renderWorkspace();
        showToast(id === '__new__' ? 'Item added.' : 'Requirement updated.', 'success');
      } catch (err) {
        showToast(err.message, 'error');
      }
    });

    // Edit Brief Section form submit
    document.getElementById('briefEditForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const key = document.getElementById('briefEditKey').value;
      const content = document.getElementById('briefEditTextarea').value;
      try {
        const data = await API.updateRequirement('', { brief_section_key: key, content });
        Store.setState(data.state);
        closeModal('briefEditModal');
        renderBriefView();
        showToast('Brief section updated.', 'success');
      } catch (err) {
        showToast(err.message, 'error');
      }
    });

    // Edit Conversation Reply form submit
    document.getElementById('convEditForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const data = await API.clarify({
          target_id: document.getElementById('convEditTargetId').value,
          target_type: document.getElementById('convEditTargetType').value,
          question_text: document.getElementById('convEditQuestion').value,
          answer: document.getElementById('convEditAnswer').value.trim(),
          answer_source: document.getElementById('convEditSource').value,
          action: 'answer',
        });
        Store.setState(data.state);
        closeModal('convEditModal');
        renderWorkspace();
        showToast('Clarification reply updated.', 'success');
      } catch (err) {
        showToast(err.message, 'error');
      }
    });
  }

  async function hydrateSession() {
    // Check server session first; if empty and user opted into sessionStorage, restore snapshot!
    try {
      const serverData = await API.getState();
      if (serverData.has_state && serverData.state) {
        Store.setState(serverData.state);
        const ta = document.getElementById('clientMessageInput');
        if (ta) {
          ta.value = serverData.state.original_message || '';
          updateCharCounter();
        }
        return;
      }
    } catch (_e) { /* offline/startup ignore */ }

    const snap = Store.loadSnapshot();
    if (snap && snap.original_message) {
      try {
        const restored = await API.restoreState(snap);
        if (restored.state) {
          Store.setState(restored.state);
          const ta = document.getElementById('clientMessageInput');
          if (ta) {
            ta.value = restored.state.original_message || '';
            updateCharCounter();
          }
          showToast('Draft restored from your browser session.', 'info');
        }
      } catch (_e) { /* ignore */ }
    }
  }

  document.addEventListener('DOMContentLoaded', async () => {
    Store.init();
    applyTheme(Store.getTheme());
    wireEvents();
    updateCharCounter();
    refreshIcons();
    try {
      const aiRes = await API.getAiStatus();
      updateHeaderAiPill(aiRes.ai || {});
    } catch (_e) {
      updateHeaderAiPill({ gemini_configured: false, fallback_reason: 'Backend unavailable' });
    }
    await hydrateSession();
    switchView('input');
  });
})(window, document);
