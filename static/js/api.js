/**
 * BriefReady REST API Client
 * Sends an isolated per-tab X-Session-ID header so multiple users never collide.
 */
(function (window) {
  'use strict';

  const SESSION_KEY = 'briefready_session_id';

  function getOrCreateSessionId() {
    try {
      let sid = window.sessionStorage.getItem(SESSION_KEY);
      if (!sid || !/^[a-zA-Z0-9_-]{8,64}$/.test(sid)) {
        const rand = (window.crypto && window.crypto.randomUUID)
          ? window.crypto.randomUUID().replace(/-/g, '')
          : ('br_' + Math.random().toString(36).slice(2) + Date.now().toString(36));
        sid = rand.slice(0, 32);
        window.sessionStorage.setItem(SESSION_KEY, sid);
      }
      return sid;
    } catch (_e) {
      if (!window.__brFallbackSid) {
        window.__brFallbackSid = 'br_' + Math.random().toString(36).slice(2) + Date.now().toString(36);
      }
      return window.__brFallbackSid;
    }
  }

  async function request(url, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), options.timeout || 15000);
    const sid = getOrCreateSessionId();

    const headers = Object.assign(
      {
        'Content-Type': 'application/json',
        'X-Session-ID': sid,
      },
      options.headers || {}
    );

    try {
      const response = await fetch(url, {
        method: options.method || 'GET',
        headers,
        body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
        credentials: 'same-origin',
        signal: controller.signal,
      });

      let data;
      try {
        data = await response.json();
      } catch (_parseErr) {
        throw new Error('Server returned an unexpected response.');
      }

      if (data && data.session_id && /^[a-zA-Z0-9_-]{8,64}$/.test(data.session_id)) {
        try {
          window.sessionStorage.setItem(SESSION_KEY, data.session_id);
        } catch (_e) { /* ignore storage restrictions */ }
      }

      if (!response.ok || !data.ok) {
        throw new Error((data && data.error) || 'Request failed. Please try again.');
      }
      return data;
    } catch (err) {
      if (err.name === 'AbortError') {
        throw new Error('The request timed out. Please check your connection and try again.');
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  window.BriefAPI = {
    getHealth: () => request('/api/health'),
    getAiStatus: () => request('/api/ai-status'),
    getSamples: () => request('/api/samples'),
    getState: () => request('/api/state'),
    analyse: (message) => request('/api/analyse', { method: 'POST', body: { message }, timeout: 30000 }),
    retryAi: () => request('/api/retry-ai', { method: 'POST', body: {}, timeout: 30000 }),
    clarify: (payload) => request('/api/clarify', { method: 'POST', body: payload, timeout: 30000 }),
    updateRequirement: (id, updates) => request('/api/update-requirement', { method: 'POST', body: { id, updates } }),
    clientReview: (payload) => request('/api/client-review', { method: 'POST', body: payload }),
    generateBrief: () => request('/api/generate-brief', { method: 'POST', body: {} }),
    checkScope: (message) => request('/api/check-scope', { method: 'POST', body: { message }, timeout: 30000 }),
    scopeAction: (check_id, change_id, action) =>
      request('/api/scope-action', { method: 'POST', body: { check_id, change_id, action } }),
    restoreState: (state) => request('/api/restore', { method: 'POST', body: { state } }),
    reset: () => request('/api/reset', { method: 'POST', body: {} }),
    exportPdf: async () => {
      const sid = getOrCreateSessionId();
      const response = await fetch('/api/export-pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Session-ID': sid },
        body: JSON.stringify({}),
        credentials: 'same-origin',
      });
      if (!response.ok) {
        let errMsg = 'Failed to generate PDF.';
        try {
          const j = await response.json();
          if (j && j.error) errMsg = j.error;
        } catch (_e) { /* ignore */ }
        throw new Error(errMsg);
      }
      const disp = response.headers.get('Content-Disposition') || '';
      const match = /filename="?([^"]+)"?/i.exec(disp);
      const filename = (match && match[1]) || 'BriefReady-Project-Brief.pdf';
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      return filename;
    },
  };
})(window);
