import { useState, useEffect, useCallback, useRef } from "react";

// Loading data (R7b) — one way for every page:
//  · a timeout and one automatic retry (a slow or dropped first request after
//    a quiet spell used to leave pages empty until a refresh);
//  · what's already loaded is kept in memory for this tab, so going back to
//    a page shows it at once while it refreshes. Never written to the device.

const memory = new Map();                 // url -> data
const MAX_ENTRIES = 80;
const sleep = ms => new Promise(r => setTimeout(r, ms));

export class HttpError extends Error {
  constructor(status, data) {
    super((data && data.error) || `Request failed (${status})`);
    this.status = status;
    this.data = data;
  }
}

function remember(url, data) {
  memory.delete(url);
  memory.set(url, data);
  if (memory.size > MAX_ENTRIES) memory.delete(memory.keys().next().value);
}

// The viewer's city (places.js; the shell sets it): every call to the site's
// API names it, so pages without a club show that city's theatres — and
// remembered copies are kept per city.
let requestCity = null;
export const setRequestCity = city => { requestCity = city || null; };
export function withCity(url) {
  if (!requestCity || !/\/api\//.test(url) || /\/api\/internal\//.test(url) || /[?&]city=/.test(url)) return url;
  return `${url}${url.includes("?") ? "&" : "?"}city=${encodeURIComponent(requestCity)}`;
}

export const cachedJson = url => memory.get(withCity(url));
export const clearCache = () => memory.clear();           // on sign-in / sign-out

// `cache: false` for lookups not worth remembering (type-ahead, polling).
export async function getJson(url, { timeout = 25000, retries = 1, signal, cache = true } = {}) {
  url = withCity(url);
  for (let attempt = 0; ; attempt += 1) {
    const ctl = new AbortController();
    const abort = () => ctl.abort();
    signal?.addEventListener("abort", abort);
    const timer = setTimeout(abort, timeout);
    try {
      const r = await fetch(url, { credentials: "include", signal: ctl.signal });
      // An answer cut off part-way is a failure, never "no data" (which would be remembered).
      const data = r.ok && r.status !== 204 ? await r.json() : await r.json().catch(() => null);
      if (r.ok) {
        if (cache) remember(url, data);
        return data;
      }
      const err = new HttpError(r.status, data);
      if (r.status < 500 || attempt >= retries) throw err;      // a 4xx won't fix itself
    } catch (e) {
      if (signal?.aborted || e instanceof HttpError || attempt >= retries) throw e;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
    }
    await sleep(800 * (attempt + 1));
  }
}

// Live updates: an action that changes what other widgets show says so —
// changed("kernels") after a game pays, a check-in, kernels given — and every
// widget loaded with useJson(url, { refreshOn: "kernels" }) reloads, keeping
// what it shows until the new numbers arrive. They also reload when you come
// back to the tab (kernels earned in Discord, or by someone else).
const topic = name => `cinemaclub:${name}`;
export const changed = name => window.dispatchEvent(new Event(topic(name)));

// { data, error, loading, reload } for a URL (null = don't load). Shows the
// remembered copy straight away, then the fresh one.
export function useJson(url, { keep = false, refreshOn = null } = {}) {
  const [data, setData] = useState(() => (url ? cachedJson(url) ?? null : null));
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(!!url);
  const [tick, setTick] = useState(0);
  const last = useRef(data);
  last.current = data;

  useEffect(() => {
    if (!url) { setLoading(false); return undefined; }
    const ctl = new AbortController();
    const hit = cachedJson(url);
    setData(hit ?? (keep ? last.current : null));
    setError(null);
    setLoading(true);
    getJson(url, { signal: ctl.signal })
      .then(d => { if (!ctl.signal.aborted) { setData(d); setLoading(false); } })
      .catch(e => { if (!ctl.signal.aborted) { setError(e); setLoading(false); } });
    return () => ctl.abort();
  }, [url, tick, keep]);

  const reload = useCallback(() => setTick(t => t + 1), []);

  useEffect(() => {
    if (!url || !refreshOn) return undefined;
    const onVisible = () => { if (!document.hidden) reload(); };
    window.addEventListener(topic(refreshOn), reload);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener(topic(refreshOn), reload);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [url, refreshOn, reload]);
  return { data, error, loading, reload };
}

// Something you load and then change in place (settings, your alerts):
// [data, setData, error, reload]. Always a fresh copy: the remembered one is
// from before your change.
export function useEditable(url) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const now = useRef(url);
  now.current = url;
  const reload = useCallback(() => {
    if (!url) return;
    setError(null);
    getJson(url, { cache: false })
      .then(d => { if (now.current === url) setData(d); })
      .catch(e => { if (now.current === url) setError(e); });
  }, [url]);
  useEffect(() => { setData(null); reload(); }, [reload, url]);
  return [data, setData, error, reload];
}

// Sending (R9b): one way to POST / PUT / DELETE: the session cookie, JSON
// both ways (or a FormData upload), and the server's own message when it
// says no (an HttpError). A request that stalls gives up too, so the button
// that sent it comes back: after a minute (the AI ones are slow), longer for
// an upload. `keepalive`: it still arrives if you leave the page right after.
export async function send(url, method = "POST", body, { timeout, keepalive } = {}) {
  const form = body instanceof FormData;
  const ctl = new AbortController();
  let timer;
  const late = new Promise((_, no) => {
    timer = setTimeout(() => {
      ctl.abort();
      no(new HttpError(0, { error: "That's taking too long. Check your connection and try again." }));
    }, timeout ?? (form ? 180000 : 60000));
  });
  const answer = (async () => {
    let r;
    try {
      r = await fetch(withCity(url), {
        method, credentials: "include", signal: ctl.signal, keepalive,
        headers: body === undefined || form ? undefined : { "Content-Type": "application/json" },
        body: body === undefined || form ? body : JSON.stringify(body),
      });
    } catch {
      throw new HttpError(0, { error: "Couldn't reach the server. Try again." });
    }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new HttpError(r.status, data);
    return data;
  })();
  try { return await Promise.race([answer, late]); }
  finally { clearTimeout(timer); }
}

export const AI_WAIT = { timeout: 120000 };        // an answer the AI writes: a slow model is tried again, then another

// The actions many pages share.
// Both can move kernels (a check-in, being first going), so kernel widgets refresh.
const thenKernels = p => p.then(d => { changed("kernels"); return d; });
export const rsvp = (apiBase, showtimeId, status, groupId) =>
  thenKernels(send(`${apiBase}/api/rsvp`, "POST", { showtime_id: showtimeId, status, group_id: groupId }));
export const attend = (apiBase, showtimeId, status) =>
  thenKernels(send(`${apiBase}/api/attendance`, "POST", { showtime_id: showtimeId, status }));
export const toggleWatch = (apiBase, movieId) => send(`${apiBase}/api/watchlist`, "POST", { movie_id: movieId });
export const hideFilm = (apiBase, movieId) =>                       // "Not for me" (R13): out of For you
  send(`${apiBase}/api/me/taste/items`, "POST", { kind: "hide", movie_id: movieId });
