import { keep, recall } from "./storage";

// Asking to join a club takes signing in, which leaves the invite's page (/join/<token>) and comes back. That
// somebody pressed Ask there is kept on this device, and never in the address: a link that asked by itself would ask
// for whoever opened it. (An email opened in another browser has it from the server: Login, VerifySignin.)
const KEY = "cinemaclub_join_ask", LASTS_MS = 60 * 60 * 1000;

export const joinPath = token => `/join/${token}`;
export const joinToken = path => /^\/join\/([\w-]+)$/.exec(path || "")?.[1] || null;
export const rememberAsk = token => keep(KEY, `${token} ${Date.now()}`);
// Whether Ask was pressed for this link a moment ago. It's asked once, and forgotten.
export function takeAsk(token) {
  const [asked, at] = (recall(KEY) || "").split(" ");
  if (asked === token) keep(KEY, null);
  return asked === token && Date.now() - Number(at) < LASTS_MS;
}
