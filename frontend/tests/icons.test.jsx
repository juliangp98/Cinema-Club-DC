import { readdirSync, readFileSync, statSync } from "fs";
import { join } from "path";
import { render, screen } from "@testing-library/react";
import { shapes } from "../brand/ui-icons.mjs";
import Icon from "../src/ui/Icon";
import { SHAPES } from "../src/ui/iconShapes";

// The site's own icons (frontend/brand/ui). What may still be an emoji is tests/backend/test_emoji.py.

const SRC = join(__dirname, "../src");
const files = dir => readdirSync(dir).flatMap(f => {
  const path = join(dir, f);
  return statSync(path).isDirectory() ? files(path) : /\.jsx$/.test(f) ? [path] : [];
});

test("the icons are as they were drawn: after changing a drawing, run frontend/brand/ui-icons.mjs", () => {
  expect(readFileSync(join(SRC, "ui/iconShapes.jsx"), "utf8")).toBe(shapes());
});

test("every icon the site asks for exists, and no page draws its own", () => {
  const asked = files(SRC).flatMap(path => [...readFileSync(path, "utf8").matchAll(/<Icon name="([\w-]+)"|\bicon(?:: |=)"([a-z_]+)"/g)].map(m => m[1] || m[2]));
  expect(asked.length).toBeGreaterThan(20);
  expect(asked.filter(name => !SHAPES[name])).toEqual([]);
  const drawn = files(SRC).filter(path => /<svg/.test(readFileSync(path, "utf8"))).map(path => path.slice(SRC.length + 1)).sort();
  expect(drawn).toEqual(["ui/Icon.jsx", "ui/Loading.jsx", "ui/TheatreMap.jsx"]);      // the icons, the spinning reel, the map
});

test("beside a word an icon is silent; alone it says what it means", () => {
  const { container } = render(<><Icon name="stub" /><Icon name="lock" size={14} label="Locked" /></>);
  expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  expect(screen.getAllByRole("img")).toHaveLength(1);
  expect(screen.getByRole("img", { name: "Locked" })).toHaveAttribute("stroke-width", "2");
});
