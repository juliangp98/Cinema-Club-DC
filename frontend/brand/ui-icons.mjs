// The icons used in place of emoji, on the site and in Discord. The drawings are ui/*.svg; ui/names.json says
// what each one means and where it's used. After changing or adding one, run
//
//   CHROME=/path/to/chrome node frontend/brand/ui-icons.mjs
//
// and commit what it writes (the build doesn't run it):
//   src/ui/iconShapes.jsx   what <Icon name="..."> draws (ui/Icon.jsx)
//   bot/icons/*.png         the same drawings as pictures, for Discord
//
// The look (style guide, Icons): a 24 grid, a 1.8 line with round ends, one color, and the punch: boxes have
// their top right corner bitten off, as if a conductor had clipped it. One bite an icon. Only the stub is torn.
import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "fs";
import { dirname, join } from "path";
import { fileURLToPath } from "url";
import { png, sized } from "./draw.mjs";

const HERE = dirname(fileURLToPath(import.meta.url)), UI = join(HERE, "ui"), BOT = join(HERE, "../../bot/icons");
const DISCORD_GOLD = "#b08230";             // the site's gold is too pale on Discord's light theme; this reads on both
const names = JSON.parse(readFileSync(join(UI, "names.json"), "utf8"));
const drawing = name => readFileSync(join(UI, `${name}.svg`), "utf8");

export function shapes() {
  const camel = s => s.replace(/ (stroke|fill)-(\w)(\w*)=/g, (_, a, b, c) => ` ${a}${b.toUpperCase()}${c}=`).replace(/"\/>/g, '" />');
  const inside = name => camel(drawing(name).match(/<\/title>\s*([\s\S]*?)\s*<\/svg>/)[1].replace(/\n\s*/g, ""));
  return `// Written by frontend/brand/ui-icons.mjs from the drawings in frontend/brand/ui. Change those, not this.
export const SHAPES = {
${Object.entries(names).filter(([, n]) => n.site).map(([name]) => `  ${name}: <>${inside(name)}</>,`).join("\n")}
};
`;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  writeFileSync(join(HERE, "../src/ui/iconShapes.jsx"), shapes());
  mkdirSync(BOT, { recursive: true });
  for (const old of readdirSync(BOT)) if (old.endsWith(".png")) rmSync(join(BOT, old));
  for (const [name, { discord }] of Object.entries(names)) {
    if (!discord) continue;
    const art = sized(drawing(name).replaceAll("currentColor", DISCORD_GOLD).replace('stroke-width="1.8"', 'stroke-width="2.2"'), 128);
    writeFileSync(join(BOT, `${name}.png`), png(art, 128));
  }
}
