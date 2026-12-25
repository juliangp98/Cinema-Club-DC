import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import DeleteAccount from "../src/pages/DeleteAccount";
import PersonLink from "../src/ui/PersonLink";
import Avatar from "../src/ui/Avatar";
import { answerAsk, mockApi, myPage, renderPage, reply } from "./support";

// Deleting your account: what goes and stays, that it's you, and the button; and signing out everywhere else.

const user = { id: 1, name: "Ana", email: "ana@x.test", is_guest: false, avatar_kind: "initials", avatar_color: "#e8a838", discord_linked: true, bio: "" };
const about = { films: 41, comments: 1, polls: 0, clubs: [], confirm: { email: "ana@x.test", discord: true }, sure: false };
const show = (route = "/delete-account", props = {}) => {
  const onGone = vi.fn(), onLogin = vi.fn();
  renderPage(<DeleteAccount user={user} apiBase="" onLogin={onLogin} onGone={onGone} {...props} />, { route });
  return { onGone, onLogin };
};

test("says what goes and what stays, and can't be pressed before you've confirmed", async () => {
  const calls = mockApi({ "GET /api/me/leaving": about, "POST /api/me/leaving/email": { sent: true, email: "ana@x.test" } });
  show();
  expect(await screen.findByText(/41 films and 1 comment|41 films, 1 comment/)).toBeInTheDocument();
  expect(screen.getByText(/A former member/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Delete my account" })).toBeNull();
  expect(screen.getByRole("link", { name: "Confirm with Discord" })).toHaveAttribute("href", "/api/auth/discord/start?mode=sure&next=%2Fdelete-account");
  await act(async () => { await userEvent.click(screen.getByRole("button", { name: "Email me a link" })); });
  expect(await screen.findByText(/sent to ana@x.test/)).toBeInTheDocument();
  expect(calls.some(c => c.method === "DELETE")).toBe(false);
});

test("the emailed link confirms on a press, not by being opened", async () => {
  const calls = mockApi({ "POST /api/auth/leaving": { user }, "GET /api/me/leaving": { ...about, sure: true } });
  const { onLogin } = show("/delete-account?token=abc", { user: null });
  expect(screen.getByText(/Nothing is deleted yet/)).toBeInTheDocument();
  expect(calls).toHaveLength(0);
  await act(async () => { await userEvent.click(screen.getByRole("button", { name: "It's me" })); });
  expect(calls[0].body).toEqual({ token: "abc" });
  expect(onLogin).toHaveBeenCalledWith(user);
});

test("an old link says so, with the way to a new one", async () => {
  mockApi({ "POST /api/auth/leaving": reply(400, { error: "That link has run out, or it's been used. Ask for a new one." }) });
  show("/delete-account?token=old");
  await userEvent.click(screen.getByRole("button", { name: "It's me" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("run out");
  expect(screen.getByRole("link", { name: "Ask for a new link" })).toHaveAttribute("href", "/delete-account");
});

test("confirmed: it asks once more, deletes, and says it's done", async () => {
  const calls = mockApi({ "GET /api/me/leaving": { ...about, sure: true }, "DELETE /api/me": { gone: true } });
  const { onGone } = show();
  await userEvent.click(await screen.findByRole("button", { name: "Delete my account" }));
  await act(async () => { await answerAsk("Delete your account for good?", "Keep it"); });
  expect(calls.some(c => c.method === "DELETE")).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: "Delete my account" }));
  await act(async () => { await answerAsk("Delete your account for good?", "Delete it"); });
  expect(await screen.findByRole("heading", { name: "Your account is deleted" })).toBeInTheDocument();
  expect(onGone).toHaveBeenCalledTimes(1);
});

test("a club's only admin is told what to do first", async () => {
  mockApi({ "GET /api/me/leaving": { ...about, sure: true, clubs: [{ name: "Film Fans", slug: "film-fans" }, { name: "Noir Club", slug: "noir" }] } });
  show();
  expect(await screen.findByText(/only admin of Film Fans and Noir Club/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Delete my account" })).toBeNull();
});

test("somebody who's gone has a name and no page", () => {
  const gone = { id: 7, name: "A former member", gone: true };
  renderPage(<><PersonLink user={gone} /><Avatar user={gone} link /></>);
  expect(screen.getByText("A former member")).toBeInTheDocument();
  expect(screen.queryByRole("link")).toBeNull();
});

test("Settings, Account: signing out everywhere else, and the way to deleting it", async () => {
  const calls = mockApi({ "GET /api/me/calendar": { personal: "https://x.test/c", clubs: [] }, "POST /api/me/sign-out-everywhere": { ok: true } });
  myPage("account", user);
  expect(await screen.findByRole("link", { name: "Delete…" })).toHaveAttribute("href", "/delete-account");
  await userEvent.click(screen.getByRole("button", { name: "Sign out everywhere else" }));
  await act(async () => { await answerAsk("Sign out everywhere else?", "Sign out"); });
  await waitFor(() => expect(calls.some(c => c.path === "/api/me/sign-out-everywhere")).toBe(true));
});
