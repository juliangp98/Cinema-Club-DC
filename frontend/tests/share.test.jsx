import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ShareResult, { wordsOf } from "../src/ui/ShareResult";
import { renderPage } from "./support";

// A result to send somebody: copied on a computer, sent the phone's own way on a phone, with a picture when there's one.
const SEND = { title: "Marquee, Dec 26", marks: "💡💡💡💡🌑🌑", said: "Solved it with 5 letters", path: "/play/puzzles" };
const WORDS = "Cinema Club DC: Marquee, Dec 26\n💡💡💡💡🌑🌑\nSolved it with 5 letters\nhttps://cinemaclubdc.com/play/puzzles";
const press = () => userEvent.click(screen.getByRole("button", { name: "Share your result: Marquee, Dec 26" }));

function phone(share, extra = {}) {
  vi.stubGlobal("matchMedia", q => ({ matches: q.includes("coarse"), addEventListener() {}, removeEventListener() {} }));
  Object.assign(navigator, { share, ...extra });
}
afterEach(() => { vi.unstubAllGlobals(); delete navigator.share; delete navigator.canShare; });

test("the words, and nothing without a result", () => {
  expect(wordsOf(SEND)).toBe(WORDS);
  const { container } = renderPage(<ShareResult send={null} />);
  expect(container.querySelector(".share-result")).toBeNull();
});

test("on a computer it copies, and says so", async () => {
  const user = userEvent.setup();
  renderPage(<ShareResult send={SEND} />);
  await user.click(screen.getByRole("button", { name: "Share your result: Marquee, Dec 26" }));
  expect(await screen.findByText("Copied")).toBeInTheDocument();
  expect(await navigator.clipboard.readText()).toBe(WORDS);
});

test("on a phone it's the phone's own, and changing your mind is fine", async () => {
  const share = vi.fn().mockRejectedValueOnce(Object.assign(new Error("no"), { name: "AbortError" })).mockResolvedValue();
  phone(share);
  renderPage(<ShareResult send={SEND} />);
  await press();
  expect(share).toHaveBeenCalledWith({ text: WORDS });
  expect(screen.queryByText("Copied")).toBeNull();
});

test("with a picture, where the phone takes them", async () => {
  const share = vi.fn().mockResolvedValue();
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, blob: async () => new Blob(["x"], { type: "image/jpeg" }) })));
  phone(share, { canShare: () => true });
  renderPage(<ShareResult send={SEND} picture="/card.jpg" />);
  await waitFor(() => expect(fetch).toHaveBeenCalledWith("/card.jpg"));
  await new Promise(r => setTimeout(r, 0));
  await press();
  expect(share.mock.calls[0][0].files[0]).toBeInstanceOf(File);
});
