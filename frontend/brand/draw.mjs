// What both drawing scripts here use: a page or a drawing as a PNG, by way of Chrome.
import { execFileSync } from "child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "fs";
import { tmpdir } from "os";
import { join } from "path";

export function png(page, width, height = width) {
  const dir = mkdtempSync(join(tmpdir(), "icons-")), html = join(dir, "page.html"), out = join(dir, "out.png");
  writeFileSync(html, `<!doctype html><meta charset="utf-8"><style>body{margin:0}svg{display:block}</style>${page}`);
  execFileSync(process.env.CHROME, ["--headless", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
    "--force-device-scale-factor=1", `--window-size=${width},${height}`, "--virtual-time-budget=8000",
    `--user-data-dir=${join(dir, "profile")}`, `--screenshot=${out}`, `file://${html}`], { stdio: "ignore" });
  return readFileSync(out);
}
export const sized = (drawing, size) => drawing.replace("<svg ", `<svg width="${size}" height="${size}" `);
