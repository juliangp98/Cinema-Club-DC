import { screen } from "@testing-library/react";
import { roomy, setRoomy } from "../src/jsx/roomy";
import { renderPage } from "./support";

// Room after emoji, for browsers that draw them wider than the space they give (jsx/roomy.js).

const EN = "\u2002";
afterEach(() => setRoomy(false));

test("the space after an emoji gets wider, in one string or across two", () => {
  expect(roomy("🍿 Kernels")).toBe(`🍿${EN}Kernels`);
  expect(roomy("⚔️ Challenge 🏆 titles")).toBe(`⚔️${EN}Challenge 🏆${EN}titles`);
  expect(roomy("147 🍿")).toBe("147 🍿");
  expect(roomy(["🧠", " ", "Trivia"])).toEqual(["🧠", EN, "Trivia"]);
  const plain = ["Round ", 2, " of ", 3];
  expect(roomy(plain)).toBe(plain);
});

test("every element does it, once it's switched on", () => {
  const Label = ({ icon, children }) => <p>{icon} {children}</p>;
  const { unmount } = renderPage(<Label icon="🎬">Tonight</Label>);
  expect(screen.getByText(/Tonight/).textContent).toBe("🎬 Tonight");
  unmount();
  setRoomy(true);
  renderPage(<Label icon="🎬">Tonight</Label>);
  expect(screen.getByText(/Tonight/).textContent).toBe(`🎬${EN}Tonight`);
});
