/**
 * Studify Frontend – State Management (ES Module)
 *
 * Manages default state creation, localStorage persistence, and debounced
 * synchronization with the Flask backend via api.js.
 */

import { api, getToken, setToken } from './api.js';

export const STORAGE_KEY = 'studify_state_v2';

let syncTimer = null;

/** Build a clean default workspace state matching studify.html. */
export function getDefaultState() {
  return {
    remembered: false,
    loggedIn: false,
    profile: {
      name: 'Matthew Amos Negrido',
      studno: '',
      email: 'you@school.edu',
      school: 'Polytechnic University of the Philippines',
      program: 'BSCpE',
      year: '2nd Year',
      xp: 0,
      level: 1,
    },
    options: {
      theme: 'light',
      reduceMotion: false,
      soundEffects: true,
      focus: 25,
      short: 5,
      long: 15,
      dailyGoal: 2,
      weekStart: 'Monday',
      studyReminders: true,
      streakAlerts: true,
      taskDeadlines: true,
      groupInvites: false,
      showLeaderboards: true,
      publicProfile: false,
    },
    terms: [],
    courses: [],
    courseData: {},
    bag: [],
    tasks: {},
    decks: {
      quiz: [],
      deck: [],
    },
    materials: [],
    chats: [],
    addedFriends: [],
  };
}

/** Load state from localStorage safely, merging with defaults. */
export function loadState() {
  const def = getDefaultState();
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return def;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return def;

    return {
      ...def,
      ...parsed,
      profile: { ...def.profile, ...(parsed.profile || {}) },
      options: { ...def.options, ...(parsed.options || {}) },
      terms: Array.isArray(parsed.terms) ? parsed.terms : def.terms,
      courses: Array.isArray(parsed.courses) ? parsed.courses : def.courses,
      courseData:
        parsed.courseData && typeof parsed.courseData === 'object'
          ? parsed.courseData
          : def.courseData,
      bag: Array.isArray(parsed.bag) ? parsed.bag : def.bag,
      tasks:
        parsed.tasks && typeof parsed.tasks === 'object' ? parsed.tasks : def.tasks,
      decks:
        parsed.decks && parsed.decks.quiz && parsed.decks.deck
          ? parsed.decks
          : def.decks,
      materials: Array.isArray(parsed.materials) ? parsed.materials : def.materials,
      chats: Array.isArray(parsed.chats) ? parsed.chats : def.chats,
      addedFriends: Array.isArray(parsed.addedFriends)
        ? parsed.addedFriends
        : def.addedFriends,
    };
  } catch {
    return def;
  }
}

/** Persist state locally and debounce-sync to the backend if authenticated. */
export function saveState(state) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch (err) {
    console.warn('Could not save state to localStorage:', err);
  }

  if (getToken()) {
    clearTimeout(syncTimer);
    syncTimer = setTimeout(() => {
      api.state.save(state).catch(() => {
        // Silently ignore offline sync errors; localStorage retains the data
      });
    }, 350);
  }
}

/** Clear all local session/state data and reload the app. */
export function resetState() {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore
  }
  setToken(null);
  location.reload();
}
