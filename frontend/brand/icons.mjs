// Draws the site's icon at every size, from the one shape below: the District
// of Columbia's outline as a torn ticket. The Potomac is the tear, the
// Anacostia the perforation, the three stars are the flag's.
//
//   CHROME=/path/to/chrome node frontend/brand/icons.mjs
//
// Run it after changing the shape or a color, and commit what it writes (the
// build doesn't run it). Renaming the files matters when the picture changes:
// browsers and Cloudflare keep a file for 30 days under the same name.
import { execFileSync } from "child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "fs";
import { tmpdir } from "os";
import { dirname, join } from "path";
import { fileURLToPath } from "url";
import { SITE_NAME } from "../src/site.js";

const HERE = dirname(fileURLToPath(import.meta.url)), PUBLIC = join(HERE, "../public");
const TILE = "#43101d", GOLD = "#dcb15c", CREAM = "#f5ecd7";

// The map's outline, in its own units; `at` puts it on a 512 square.
const at = (x, y, k) => [256 + (x - 573) * k, 256 + (y - 368) * k];
const list = (k, ...points) => points.map(p => at(...p, k).map(n => n.toFixed(1)).join(" ")).join(" ");
function outline(k) {
  const p = (...points) => list(k, ...points);
  return `M${p([486, 92])}Q${p([512, 66], [538, 92])}L${p([791, 346])}Q${p([817, 372], [791, 398])}L${p([540, 653])}`
    + `Q${p([522, 671], [520, 646])}C${p([510, 610], [530, 570], [534, 506])}C${p([536, 470], [510, 440], [480, 405])}`
    + `C${p([460, 380], [462, 346], [430, 342])}C${p([392, 338], [370, 300], [340, 262])}Q${p([326, 250], [342, 236])}Z`;
}
function star([cx, cy], r) {
  const points = Array.from({ length: 10 }, (_, i) => {
    const a = i * Math.PI / 5, d = i % 2 ? r * 0.42 : r;
    return `${(cx + d * Math.sin(a)).toFixed(1)},${(cy - d * Math.cos(a)).toFixed(1)}`;
  });
  return `<polygon points="${points.join(" ")}"/>`;
}

// `plain`: for a browser tab, where stars and dots would blur: the outline and one clean tear.
function mark(ink, plain = false) {
  const k = plain ? 0.74 : 0.62, a = at(538, 500, k), b = at(733, 287, k);
  const line = `M${(a[0] - 20).toFixed(1)} ${(a[1] + 22).toFixed(1)}L${(b[0] + 20).toFixed(1)} ${(b[1] - 22).toFixed(1)}`;
  const punched = plain ? `<path d="${line}" stroke-width="30"/>`
    : `<path d="${line}" stroke-width="13" stroke-dasharray="1 24" stroke-linecap="round"/><g fill="#000" stroke="none">`
      + [[536, 503], [735, 289]].map(p => { const [x, y] = at(...p, k); return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="17"/>`; }).join("")
      + [440, 528, 616].map(x => star(at(x, 262, k), 27)).join("") + "</g>";
  return `<mask id="punched"><rect width="512" height="512" fill="#fff"/><g stroke="#000" fill="none">${punched}</g></mask>`
    + `<path d="${outline(k)}" fill="${ink}" mask="url(#punched)"/>`;
}
const svg = (inner, box = "0 0 512 512") => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}">${inner}</svg>`;
const tile = (radius, plain) => svg(`<rect width="512" height="512" rx="${radius}" fill="${TILE}"/>${mark(GOLD, plain)}`);

function png(page, width, height = width) {
  const dir = mkdtempSync(join(tmpdir(), "icons-")), html = join(dir, "page.html"), out = join(dir, "out.png");
  writeFileSync(html, `<!doctype html><meta charset="utf-8"><style>body{margin:0}svg{display:block}</style>${page}`);
  execFileSync(process.env.CHROME, ["--headless", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
    "--force-device-scale-factor=1", `--window-size=${width},${height}`, "--virtual-time-budget=8000",
    `--user-data-dir=${join(dir, "profile")}`, `--screenshot=${out}`, `file://${html}`], { stdio: "ignore" });
  return readFileSync(out);
}
const sized = (drawing, size) => drawing.replace("<svg ", `<svg width="${size}" height="${size}" `);
const save = (name, data) => { writeFileSync(join(PUBLIC, name), data); console.log(name, data.length); };

// An .ico is a list of PNGs: old browsers and link tools ask for /favicon.ico by name.
function ico(images) {
  const head = Buffer.alloc(6 + 16 * images.length);
  head.writeUInt16LE(1, 2); head.writeUInt16LE(images.length, 4);
  let offset = head.length;
  images.forEach(({ size, data }, i) => {
    const e = 6 + 16 * i;
    head.writeUInt8(size, e); head.writeUInt8(size, e + 1);
    head.writeUInt16LE(1, e + 4); head.writeUInt16LE(32, e + 6);
    head.writeUInt32LE(data.length, e + 8); head.writeUInt32LE(offset, e + 12);
    offset += data.length;
  });
  return Buffer.concat([head, ...images.map(i => i.data)]);
}

save("icon.svg", tile(96, true));                                          // the browser tab
save("favicon.ico", ico([16, 32, 48].map(size => ({ size, data: png(sized(tile(96, true), size), size) }))));
save("icon-192.png", png(sized(tile(112), 192), 192));                     // the installed app
save("icon-512.png", png(sized(tile(112), 512), 512));
save("icon-maskable-512.png", png(sized(tile(0), 512), 512));              // Android cuts its own shape
save("icon-apple-180.png", png(sized(tile(0), 180), 180));                 // iPhone home screen, likewise
save("icon-badge-96.png", png(sized(svg(mark("#fff", true)), 96), 96));    // Android's status bar: white on clear
save("poster-mark.svg", svg(mark("#5a1f2d"), "56 70 400 400"));            // behind the title of a film with no poster (ui/Poster.jsx)
save("poster-mark-small.svg", svg(mark("#5a1f2d", true), "56 56 400 400"));

// The card a shared link shows.
save("share-card.png", png(`<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Limelight&family=DM+Sans:wght@500&display=block">
<div style="width:1200px;height:630px;box-sizing:border-box;padding:0 60px 0 56px;background:${TILE};display:flex;align-items:center;gap:28px;color:${CREAM}">
${sized(svg(mark(GOLD), "96 66 320 380"), 390)}
<div><div style="font:400 74px/1.05 Limelight;white-space:nowrap;color:${GOLD}">${SITE_NAME}</div><div style="font:500 34px/1.35 'DM Sans';margin-top:26px">Repertory and independent film, and the people you see it with</div></div></div>`, 1200, 630));

writeFileSync(join(HERE, "discord-avatar.png"), png(sized(tile(0), 1024), 1024));     // uploaded by hand in Discord's developer page
