import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, Route, Routes, useNavigate } from "react-router-dom";
import BrowsePage from "../src/pages/BrowsePage";
import SearchBox from "../src/ui/SearchBox";
import { mockApi, renderPage, reply } from "./support";

// Browse, its Filters sheet and the search box.

const film = (id, title) => ({ movie: { id, title, poster_url: "p.jpg" }, next: null, theatres: [] });
const page = (films, extra = {}) => ({ films, total: films.length, next_offset: null, regions: {}, announced: [],
                                       facets: { genres: { horror: 2, comedy: 1 } }, ...extra });
const later = () => { let go; const p = new Promise(r => { go = r; }); return [p, go]; };

test("a tapped filter keeps the films, the sheet and your place in it while the next ones load", async () => {
  const [slow, go] = later();
  mockApi({ "GET /api/theatres": [],
            "GET /api/discover/browse": (_, path) => (path.includes("genres=horror") ? slow : page([film(1, "ALIEN"), film(2, "BIG")])) });
  renderPage(<BrowsePage apiBase="" groupId={null} user={null} />, { route: "/browse" });
  await screen.findByText("ALIEN");
  await userEvent.click(screen.getByRole("button", { name: "Filters" }));
  const sheet = screen.getByRole("dialog", { name: "Filters" });
  const horror = within(sheet).getByRole("button", { name: /horror/ });
  await userEvent.click(horror);
  // Still the same button, still focused, and the genres are still there.
  expect(within(sheet).getByRole("button", { name: /horror/ })).toBe(horror);
  expect(horror).toHaveFocus();
  expect(horror).toHaveAttribute("aria-pressed", "true");
  expect(within(sheet).getByRole("button", { name: /comedy/ })).toBeInTheDocument();
  expect(within(sheet).getByRole("button", { name: "Show films" })).toBeInTheDocument();
  expect(screen.getByText("ALIEN")).toBeInTheDocument();
  await act(async () => go(page([film(1, "ALIEN")])));
  expect(await within(sheet).findByRole("button", { name: "Show 1 film" })).toBeInTheDocument();
  expect(screen.queryByText("BIG")).toBeNull();
});

test("filters that couldn't be looked up say so, instead of the last films", async () => {
  mockApi({ "GET /api/theatres": [],
            "GET /api/discover/browse": (_, path) => (path.includes("when=tonight") ? reply(400, {}) : page([film(1, "ALIEN")])) });
  renderPage(<BrowsePage apiBase="" groupId={null} user={null} />, { route: "/browse" });
  await screen.findByText("ALIEN");
  await userEvent.click(screen.getByRole("button", { name: "Tonight" }));
  expect(await screen.findByText("Couldn't load films.")).toBeInTheDocument();
  expect(screen.queryByText("ALIEN")).toBeNull();
});

test("Load more: says when it didn't work, and Back shows what you'd opened", async () => {
  let fail = true;
  mockApi({ "GET /api/theatres": [],
            "GET /api/discover/browse": (_, path) => (!path.includes("offset=1") ? page([film(1, "ALIEN")], { total: 2, next_offset: 1 })
              : fail ? reply(404, {}) : page([film(2, "BIG")], { total: 2 })) });
  renderPage(
    <Routes>
      <Route path="/browse" element={<><BrowsePage apiBase="" groupId={null} user={null} /><Link to="/films/2">open</Link></>} />
      <Route path="/films/2" element={<Back />} />
    </Routes>, { route: "/browse" });
  await userEvent.click(await screen.findByRole("button", { name: "Load more" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load more films. Try again.");
  fail = false;
  await userEvent.click(screen.getByRole("button", { name: "Load more" }));
  await screen.findByText("BIG");
  expect(screen.queryByRole("alert")).toBeNull();
  await userEvent.click(screen.getByRole("link", { name: "open" }));
  await userEvent.click(screen.getByRole("button", { name: "back" }));
  expect(screen.getByText("BIG")).toBeInTheDocument();
});

function Back() {
  const navigate = useNavigate();
  return <button onClick={() => navigate(-1)}>back</button>;
}

test("suggestions still on their way don't open over the results once you've searched", async () => {
  const [slow, go] = later();
  const calls = mockApi({ "GET /api/search/suggest": slow });
  const onSearch = vi.fn();
  renderPage(<SearchBox onSearch={onSearch} onApply={() => {}} />);
  await userEvent.type(screen.getByRole("combobox"), "alien");
  await waitFor(() => expect(calls.length).toBe(1));                     // asked, not answered
  await userEvent.keyboard("{Enter}");
  expect(onSearch).toHaveBeenCalledWith("alien");
  await act(async () => go({ films: [{ id: 1, title: "ALIEN" }], people: [], filters: [] }));
  expect(screen.queryByRole("listbox")).toBeNull();
  // Enter before it even asked: it never does.
  await userEvent.type(screen.getByRole("combobox"), "s{Enter}");
  await new Promise(r => setTimeout(r, 200));
  expect(calls.length).toBe(1);
});

test("club members can ask the AI from the search bar", async () => {
  const calls = mockApi({ "GET /api/search/suggest": { films: [], people: [], filters: [] },
    "POST /api/search/ai": { ai: true, explain: "70mm films this weekend", params: { format: "70mm" } } });
  const onApply = vi.fn();
  renderPage(<SearchBox onApply={onApply} groupId={1} />, { shell: { user: { id: 1, is_guest: false }, groupId: 1 } });
  const ask = screen.getByRole("button", { name: "Ask the AI" });
  expect(ask).toHaveTextContent(/^Ask$/);
  expect(ask).toBeDisabled();
  await userEvent.type(screen.getByRole("combobox", { name: "Search films" }), "a 70mm epic");
  await userEvent.click(ask);
  await waitFor(() => expect(onApply).toHaveBeenCalled());
  expect(calls.find(c => c.method === "POST").body).toEqual({ q: "a 70mm epic", group_id: 1 });
  expect(screen.getByRole("status")).toHaveTextContent("Showing: 70mm films this weekend");
});
