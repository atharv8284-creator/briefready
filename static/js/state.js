/**
 * BriefReady Client State Store with opt-in sessionStorage persistence.
 */
(function (window) {
  'use strict';

  const PERSIST_FLAG_KEY = 'briefready_persist_opt_in';
  const SNAPSHOT_KEY = 'briefready_state_snapshot';
  const THEME_KEY = 'briefready_theme';

  const Store = {
    state: null,
    activeView: 'input',
    activeFilter: 'all',
    selectedReqId: null,
    selectedQuestionSource: 'confirmed_by_client',
    selectedQuestionOption: '',
    persistEnabled: false,
    listeners: [],

    init() {
      try {
        this.persistEnabled = window.sessionStorage.getItem(PERSIST_FLAG_KEY) === 'true';
      } catch (_e) {
        this.persistEnabled = false;
      }
    },

    subscribe(fn) {
      this.listeners.push(fn);
    },

    emit() {
      for (const fn of this.listeners) {
        fn(this.state);
      }
    },

    setState(newState) {
      this.state = newState;
      this.saveSnapshotIfAllowed();
      this.emit();
    },

    setPersistEnabled(enabled) {
      this.persistEnabled = Boolean(enabled);
      try {
        window.sessionStorage.setItem(PERSIST_FLAG_KEY, this.persistEnabled ? 'true' : 'false');
        if (!this.persistEnabled) {
          window.sessionStorage.removeItem(SNAPSHOT_KEY);
        } else {
          this.saveSnapshotIfAllowed();
        }
      } catch (_e) { /* ignore */ }
    },

    saveSnapshotIfAllowed() {
      if (!this.persistEnabled || !this.state) return;
      try {
        window.sessionStorage.setItem(SNAPSHOT_KEY, JSON.stringify(this.state));
      } catch (_e) { /* ignore quota errors */ }
    },

    loadSnapshot() {
      if (!this.persistEnabled) return null;
      try {
        const raw = window.sessionStorage.getItem(SNAPSHOT_KEY);
        if (!raw) return null;
        return JSON.parse(raw);
      } catch (_e) {
        return null;
      }
    },

    clearSnapshot() {
      try {
        window.sessionStorage.removeItem(SNAPSHOT_KEY);
      } catch (_e) { /* ignore */ }
    },

    getTheme() {
      try {
        return window.localStorage.getItem(THEME_KEY) || 'light';
      } catch (_e) {
        return 'light';
      }
    },

    setTheme(theme) {
      try {
        window.localStorage.setItem(THEME_KEY, theme);
      } catch (_e) { /* ignore */ }
    },
  };

  window.BriefStore = Store;
})(window);
