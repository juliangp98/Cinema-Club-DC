import { keepHere, recallHere } from "./storage";

// Asking to join a club takes signing in, which leaves the invite's page (/join/<token>) and comes back. That
// somebody pressed Ask there is kept in that tab, and never in the address: a link that asked by itself would ask
// for whoever opened it. An email opened somewhere else brings them back to the invite, to press it there: anybody
// can have the site send an email to somebody (Login, VerifySignin).
const KEY = "cinemaclub_join_ask", LASTS_MS = 60 * 60 * 1000;

export const joinPath = token => `/join/${token}`;
export const joinToken = path => /^\/join\/([\w-]+)$/.exec(path || "")?.[1] || null;
export const rememberAsk = token => keepHere(KEY, `${token} ${Date.now()}`);
// Whether Ask was pressed for this link a moment ago. It's asked once, and forgotten.
export function takeAsk(token) {
  const [asked, at] = (recallHere(KEY) || "").split(" ");
  if (asked === token) keepHere(KEY, null);
  return asked === token && Date.now() - Number(at) < LASTS_MS;
}
