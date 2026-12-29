import { useSyncExternalStore } from "react";

// A tiny store: read it with the hook, change it with set.
export function store(initial) {
  let value = initial;
  const subs = new Set();
  const listen = (f) => (subs.add(f), () => subs.delete(f));
  return {
    get: () => value,
    set: (next) => ((value = next), subs.forEach((f) => f())),
    use: () => useSyncExternalStore(listen, () => value),
  };
}

const keep = (key, value) => {
  try {
    value == null ? localStorage.removeItem(key) : (localStorage[key] = value);
  } catch {}
};
const kept = (key) => {
  try {
    return localStorage[key] ?? null;
  } catch {
    return null;
  }
};

export const user = store(null);
export const useUser = user.use;
let token = kept("rmhToken");

// Calls the backend as whoever is signed in. Never throws: a failed request is status 0.
export async function api(url, { method = "GET", body, headers } = {}) {
  try {
    const r = await fetch(url, {
      method,
      cache: "no-cache",
      headers: {
        ...(body && { "Content-Type": "application/json" }),
        ...(token && { Authorization: `Bearer ${token}` }),
        ...headers,
      },
      body: body && JSON.stringify(body),
    });
    const data = await r.json().catch(() => null);
    if (r.status === 401 && token) signOut();
    return { status: r.status, ok: r.ok, data };
  } catch {
    return { status: 0, ok: false, data: null };
  }
}
export const session = () => token;

// Saved professors and classes: kept in this browser, and on the account once signed in.
const readList = (key) => {
  try {
    return JSON.parse(kept(key) || "[]");
  } catch {
    return [];
  }
};
const shelves = {
  professor: { key: "rmhSaved", ...store(readList("rmhSaved")) },
  course: { key: "rmhSavedClasses", ...store(readList("rmhSavedClasses")) },
};
const put = (type, list) => {
  shelves[type].set(list);
  keep(shelves[type].key, JSON.stringify(list));
};
export const useSaved = () => shelves.professor.use();
export const useSavedClasses = () => shelves.course.use();

const send = (method, itemType, itemKey) => api("/api/bookmarks", { method, body: { itemType, itemKey } });
export function toggleSaved(type, key) {
  const list = shelves[type].get();
  const on = list.includes(key);
  put(type, on ? list.filter((x) => x !== key) : [...list, key]);
  if (token) send(on ? "DELETE" : "POST", type, key);
}

// Anything saved before signing in moves to the account, then the account is the truth.
async function sync() {
  const first = await api("/api/bookmarks");
  if (!first.ok) return;
  const there = {
    professor: first.data.professors.map((p) => p.key ?? p.slug ?? p.itemKey),
    course: first.data.courses.map((c) => c.key ?? c.code ?? c.itemKey),
  };
  for (const type of ["professor", "course"]) {
    const extra = shelves[type].get().filter((k) => !there[type].includes(k));
    for (const k of extra) await send("POST", type, k);
    put(type, [...there[type], ...extra]);
  }
}

async function load() {
  const r = await api("/api/auth/me");
  if (!r.ok) return;
  user.set(r.data);
  await sync();
}
if (token) load();

// The mock's stand-in for Google sign-in: a test account on the local backend.
export async function signIn(name) {
  const r = await api("/api/auth/dev-login", { method: "POST", body: { as: name } });
  if (!r.ok) return r.data?.error || "Couldn’t sign in. Is the local backend running?";
  token = r.data.token;
  keep("rmhToken", token);
  await load();
  return null;
}
export function signOut() {
  token = null;
  keep("rmhToken", null);
  user.set(null);
  // The next person on this browser shouldn't see them.
  put("professor", []);
  put("course", []);
}

export const askingToSignIn = store(null);
export const askSignIn = (why = "Sign in with your Northeastern account") => askingToSignIn.set(why);
export const feedback = store(null);
export const openFeedback = (preset = {}) => feedback.set(preset);
