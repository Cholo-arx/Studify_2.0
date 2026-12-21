/**
 * Studify Frontend – Dedicated API Wrapper (ES Module)
 *
 * Centralizes all HTTP requests to the Python Flask backend (/api/*),
 * automatically attaches the Bearer session token, and normalizes errors.
 */

export const TOKEN_KEY = 'studify_token_v1';

// Automatically use local Flask server when served on port 3000,
// otherwise point to http://localhost:3000/api (update for production hosting).
export const API_BASE =
  (location.protocol === 'http:' || location.protocol === 'https:') &&
  location.port === '3000'
    ? `${location.origin}/api`
    : 'https://studify-backend.onrender.com/api';

/** Read the saved session token from localStorage. */
export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

/** Persist or clear the session token in localStorage. */
export function setToken(token) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // Ignore storage errors in restricted browsing modes
  }
}

/**
 * Core fetch helper for JSON API calls.
 * Throws an Error with `status` and `offline` flags on failure.
 */
async function request(path, options = {}) {
  const token = getToken();
  const isFormData = options.body instanceof FormData;
  const headers = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch (networkErr) {
    const err = new Error('Backend server is unreachable.');
    err.offline = true;
    err.cause = networkErr;
    throw err;
  }

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    const err = new Error((data && data.error) || `Request failed (${res.status})`);
    err.status = res.status;
    err.data = data;
    throw err;
  }

  return data;
}

/** High-level API client grouped by backend Blueprint. */
export const api = {
  // Health
  health: () => request('/health'),

  // Authentication (/api/auth)
  auth: {
    signup: (payload) =>
      request('/auth/signup', { method: 'POST', body: JSON.stringify(payload) }),
    login: (payload) =>
      request('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
    logout: () => request('/auth/logout', { method: 'POST' }),
  },

  // State sync (/api/state)
  state: {
    get: () => request('/state'),
    save: (state) =>
      request('/state', { method: 'PUT', body: JSON.stringify({ state }) }),
  },

  // Profile (/api/profile)
  profile: {
    get: () => request('/profile'),
    update: (payload) =>
      request('/profile', { method: 'PATCH', body: JSON.stringify(payload) }),
  },

  // Terms (/api/terms)
  terms: {
    list: () => request('/terms'),
    create: (payload) =>
      request('/terms', { method: 'POST', body: JSON.stringify(payload) }),
    update: (id, payload) =>
      request(`/terms/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    remove: (id) => request(`/terms/${id}`, { method: 'DELETE' }),
  },

  // Courses (/api/courses)
  courses: {
    list: (termId) =>
      request(termId ? `/courses?termId=${encodeURIComponent(termId)}` : '/courses'),
    create: (payload) =>
      request('/courses', { method: 'POST', body: JSON.stringify(payload) }),
    update: (id, payload) =>
      request(`/courses/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    togglePin: (id, isPinned) =>
      request(`/courses/${id}/pin`, {
        method: 'PATCH',
        body: JSON.stringify(isPinned === undefined ? {} : { isPinned }),
      }),
    gwa: () => request('/courses/gwa'),
    compute: (id) => request(`/courses/${id}/compute`, { method: 'POST' }),
    reopen: (id) => request(`/courses/${id}/reopen`, { method: 'POST' }),
    remove: (id) => request(`/courses/${id}`, { method: 'DELETE' }),
  },

  // Tasks (/api/tasks)
  tasks: {
    list: () => request('/tasks'),
    create: (payload) =>
      request('/tasks', { method: 'POST', body: JSON.stringify(payload) }),
    update: (id, payload) =>
      request(`/tasks/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  },

  // Activity logs, heatmap & streaks (/api/activity)
  activity: {
    summary: () => request('/activity'),
    log: (actionType, label = '', xp = 0, date = undefined) =>
      request('/activity', {
        method: 'POST',
        body: JSON.stringify({ actionType, label, xp, ...(date ? { date } : {}) }),
      }),
  },

  // Chats (/api/chats)
  chats: {
    list: () => request('/chats'),
    create: (payload) =>
      request('/chats', { method: 'POST', body: JSON.stringify(payload) }),
    sendMessage: (chatId, sender, text) =>
      request(`/chats/${chatId}/messages`, {
        method: 'POST',
        body: JSON.stringify({ sender, text }),
      }),
  },

  // Data Structures (/api/ds)
  ds: {
    overview: () => request('/ds/overview'),
    enqueueSession: (title, when = 'Scheduled') =>
      request('/ds/queue', {
        method: 'POST',
        body: JSON.stringify({ title, when }),
      }),
    nextSession: () => request('/ds/queue/next', { method: 'POST' }),
    pushAction: (action) =>
      request('/ds/stack/push', {
        method: 'POST',
        body: JSON.stringify({ action }),
      }),
    undo: () => request('/ds/stack/undo', { method: 'POST' }),
    redo: () => request('/ds/stack/redo', { method: 'POST' }),
    graphPath: (from, to) =>
      request(`/ds/graph/path?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`),
  },

  // Study Group, Decks, SM-2 & Server-side EXP (/api/study)
  study: {
    sections: {
      list: () => request('/study/sections'),
      create: (payload) =>
        request('/study/sections', { method: 'POST', body: JSON.stringify(payload) }),
      join: (inviteCode) =>
        request('/study/sections/join', {
          method: 'POST',
          body: JSON.stringify({ inviteCode }),
        }),
      leaderboard: (sectionId) => request(`/study/sections/${sectionId}/leaderboard`),
    },
    decks: {
      list: (kind) =>
        request(kind ? `/study/decks?kind=${encodeURIComponent(kind)}` : '/study/decks'),
      create: (payload) =>
        request('/study/decks', { method: 'POST', body: JSON.stringify(payload) }),
      get: (deckId) => request(`/study/decks/${deckId}`),
      submitAttempt: (deckId, payload) =>
        request(`/study/decks/${deckId}/attempt`, {
          method: 'POST',
          body: JSON.stringify(payload),
        }),
      dueCards: (deckId) => request(`/study/decks/${deckId}/flashcards/due`),
    },
    reviewFlashcard: (cardId, quality) =>
      request(`/study/flashcards/${cardId}/review`, {
        method: 'POST',
        body: JSON.stringify({ quality }),
      }),
    exp: () => request('/study/exp'),
  },

  // Materials, Presigned R2 Uploads, OCR Jobs & Review (/api/materials)
  materials: {
    list: () => request('/materials'),
    presign: (payload) =>
      request('/materials/presign', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    uploadLocal: (materialId, file) => {
      const form = new FormData();
      form.append('file', file);
      return request(`/materials/${materialId}/upload-local`, {
        method: 'POST',
        body: form,
      });
    },
    process: (materialId, kind = 'deck', maxItems = 10) =>
      request(`/materials/${materialId}/process`, {
        method: 'POST',
        body: JSON.stringify({ kind, maxItems }),
      }),
    status: (materialId) => request(`/materials/${materialId}/status`),
    review: (materialId) => request(`/materials/${materialId}/review`),
    publish: (materialId, payload) =>
      request(`/materials/${materialId}/publish`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    update: (materialId, payload) =>
      request(`/materials/${materialId}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }),
    remove: (materialId) => request(`/materials/${materialId}`, { method: 'DELETE' }),
  },
};
