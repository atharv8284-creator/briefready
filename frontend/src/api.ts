import type { ProjectState, SampleProject } from './types';

// Configured via VITE_API_BASE_URL in production (empty = same origin for single-service Render deploy)
const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
const SESSION_KEY = 'briefready_react_sid';

function getSessionId(): string {
  let sid = window.sessionStorage.getItem(SESSION_KEY);
  if (!sid || !/^[a-zA-Z0-9_-]{8,64}$/.test(sid)) {
    sid = (crypto.randomUUID?.().replace(/-/g, '') || `br_${Date.now()}`).slice(0, 32);
    window.sessionStorage.setItem(SESSION_KEY, sid);
  }
  return sid;
}

async function call<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Session-ID': getSessionId(),
      ...(options.headers || {}),
    },
    credentials: 'same-origin',
  });
  const data = await res.json();
  if (!res.ok || !data.ok) {
    throw new Error(data.error || 'Request failed. Please try again.');
  }
  return data as T;
}

export const BriefApi = {
  aiStatus: () =>
    call<{ ok: boolean; ai: { gemini_configured: boolean; model: string | null; reason: string | null } }>(
      '/api/ai-status'
    ),
  samples: () => call<{ ok: boolean; samples: SampleProject[] }>('/api/samples'),
  analyse: (message: string) =>
    call<{ ok: boolean; state: ProjectState }>('/api/analyse', {
      method: 'POST',
      body: JSON.stringify({ message }),
    }),
  retryAi: () =>
    call<{ ok: boolean; state: ProjectState }>('/api/retry-ai', { method: 'POST', body: '{}' }),
  clarify: (payload: {
    target_id: string;
    target_type: string;
    answer: string;
    answer_source: 'confirmed_by_client' | 'developer_suggestion' | 'still_undecided';
    action: 'answer' | 'skip' | 'ask_later' | 'not_applicable';
    question_text: string;
  }) =>
    call<{ ok: boolean; state: ProjectState }>('/api/clarify', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateRequirement: (id: string, updates: Record<string, unknown>) =>
    call<{ ok: boolean; state: ProjectState }>('/api/update-requirement', {
      method: 'POST',
      body: JSON.stringify({ id, updates }),
    }),
  checkScope: (message: string) =>
    call<{ ok: boolean; state: ProjectState }>('/api/check-scope', {
      method: 'POST',
      body: JSON.stringify({ message }),
    }),
  scopeAction: (check_id: string, change_id: string, action: string) =>
    call<{ ok: boolean; state: ProjectState }>('/api/scope-action', {
      method: 'POST',
      body: JSON.stringify({ check_id, change_id, action }),
    }),
  clientReview: (payload: { reviewer_name: string; decision: 'approve' | 'request_changes'; comment: string }) =>
    call<{ ok: boolean; state: ProjectState }>('/api/client-review', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  reset: () => call<{ ok: boolean }>('/api/reset', { method: 'POST', body: '{}' }),
  downloadPdf: async (): Promise<string> => {
    const res = await fetch(`${API_BASE}/api/export-pdf`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Session-ID': getSessionId(),
      },
      body: '{}',
      credentials: 'same-origin',
    });
    if (!res.ok) throw new Error('Could not generate PDF.');
    const disp = res.headers.get('Content-Disposition') || '';
    const match = /filename="?([^"]+)"?/i.exec(disp);
    const filename = match?.[1] || 'BriefReady-Brief.pdf';
    const blob = await res.blob();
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
