import { renderHook, waitFor } from "@testing-library/react";
import { getJson, send, HttpError, cachedJson, useJson } from "../src/api";
import { mockApi, reply } from "./support";

// One way to talk to the server (R12): every page uses these.

test("send: JSON both ways, the server's words when it says no", async () => {
  const calls = mockApi({
    "POST /api/things": body => ({ got: body }),
    "DELETE /api/things/1": reply(403, { error: "Only admins can do that." }),
  });
  expect(await send("/api/things", "POST", { a: 1 })).toEqual({ got: { a: 1 } });
  expect(fetch.mock.calls[0][1]).toMatchObject({ method: "POST", credentials: "include",
                                                  headers: { "Content-Type": "application/json" } });
  const err = await send("/api/things/1", "DELETE").catch(e => e);
  expect(err).toBeInstanceOf(HttpError);
  expect([err.status, err.message, err.data.error]).toEqual([403, "Only admins can do that.", "Only admins can do that."]);
  expect(calls.map(c => c.method)).toEqual(["POST", "DELETE"]);
});

test("send: uploads go as they are; no server at all is its own message", async () => {
  mockApi({ "POST /api/me/picture": { ok: true } });
  const form = new FormData();
  form.append("file", new Blob(["x"]), "a.png");
  await send("/api/me/picture", "POST", form);
  const opts = fetch.mock.calls[0][1];
  expect(opts.body).toBe(form);
  expect(opts.headers).toBeUndefined();                                  // the browser sets the boundary
  globalThis.fetch = vi.fn(async () => { throw new TypeError("Failed to fetch"); });
  const err = await send("/api/x", "POST", {}).catch(e => e);
  expect([err.status, err.message]).toEqual([0, "Couldn't reach the server. Try again."]);
});

test("getJson: one retry after a server error; remembered unless told not to", async () => {
  let n = 0;
  mockApi({ "GET /api/flaky": () => (n++ ? { fine: true } : reply(502, {})), "GET /api/live": { now: 1 } });
  expect(await getJson("/api/flaky")).toEqual({ fine: true });
  expect(n).toBe(2);
  expect(cachedJson("/api/flaky")).toEqual({ fine: true });
  await getJson("/api/live", { cache: false });
  expect(cachedJson("/api/live")).toBeUndefined();
  mockApi({ "GET /api/gone": reply(404, { error: "Not found" }) });
  await expect(getJson("/api/gone")).rejects.toMatchObject({ status: 404 });
  expect(fetch).toHaveBeenCalledTimes(1);                                 // a 4xx isn't retried
});

// Answers whose body can't be read (the connection dropped part-way).
const cutOff = () => ({ ok: true, status: 200, json: async () => { throw new SyntaxError("Unexpected end of JSON input"); } });

test("getJson: an answer cut off part-way is tried again, and never remembered as nothing", async () => {
  let n = 0;
  globalThis.fetch = vi.fn(async () => (n++ ? { ok: true, status: 200, json: async () => ["film"] } : cutOff()));
  expect(await getJson("/api/films")).toEqual(["film"]);
  globalThis.fetch = vi.fn(async () => cutOff());
  await expect(getJson("/api/other", { retries: 0 })).rejects.toThrow();
  expect(cachedJson("/api/other")).toBeUndefined();
});

test("useJson: a late answer for the last page doesn't replace this one's", async () => {
  const waiting = {};
  globalThis.fetch = vi.fn(url => new Promise(done => { waiting[url] = d => done({ ok: true, status: 200, json: async () => d }); }));
  const { result, rerender } = renderHook(({ url }) => useJson(url), { initialProps: { url: "/api/a" } });
  rerender({ url: "/api/b" });
  waiting["/api/b"]({ page: "b" });
  await waitFor(() => expect(result.current.data).toEqual({ page: "b" }));
  waiting["/api/a"]({ page: "a" });
  await new Promise(r => setTimeout(r, 20));
  expect(result.current.data).toEqual({ page: "b" });
});

test("send: a request that never answers gives up, so its button comes back", async () => {
  vi.useFakeTimers();
  try {
    globalThis.fetch = vi.fn(() => new Promise(() => {}));
    let err;
    send("/api/rsvp", "POST", {}).catch(e => { err = e; });
    await vi.advanceTimersByTimeAsync(59000);
    expect(err).toBeUndefined();                                          // an AI answer can take a while
    await vi.advanceTimersByTimeAsync(2000);
    expect([err.status, err.data.error]).toEqual([0, "That's taking too long. Check your connection and try again."]);
    expect(fetch.mock.calls[0][1].signal.aborted).toBe(true);
    // An answer that starts and then stalls is the same.
    err = undefined;
    globalThis.fetch = vi.fn(async () => ({ ok: true, status: 200, json: () => new Promise(() => {}) }));
    send("/api/rsvp", "POST", {}).catch(e => { err = e; });
    await vi.advanceTimersByTimeAsync(61000);
    expect(err.status).toBe(0);
  } finally { vi.useRealTimers(); }
});
