// The pages of Club settings (Club → Settings) and of your own (Me → Settings), and where every address either ever had goes now.
// A page's address is ?tab=settings&page=<key>; a #row on it lights up. Before there were pages it was all one, with only the #row:
// `was` are the ones that were a whole section (the page's title lights up), `rows` the ones that are still a row on that page.
// Links in old emails, Discord messages and bookmarks have those, so they stay here for good.
export const CLUB_SETTINGS = {
  path: "/club?tab=settings", label: "Club settings",
  pages: [
    { key: "about", label: "About the club", icon: "edit", admin: true, was: ["settings-club"], rows: ["club-settings-city", "settings-admin"] },
    { key: "theatres", label: "Theatres", icon: "theatre", was: ["settings-theatres"], rows: [] },
    { key: "games", label: "Games", icon: "games", was: ["settings-games"], rows: ["emoji-puzzles"] },
    { key: "posts", label: "What the bot posts", icon: "talk", was: ["settings-discord"], rows: ["bot-chat", "club-settings-digest", "game-posts"] },
    { key: "answers", label: "Who sees answers", icon: "lock", was: ["club-settings-answers"], rows: [] },
    { key: "server", label: "Discord server", icon: "key", was: [], rows: ["club-settings-discord-server"] },
  ],
};
export const MY_SETTINGS = {
  path: "/me?tab=settings", label: "Settings",
  pages: [
    { key: "profile", label: "Profile", icon: "user", was: ["settings-profile"], rows: [] },
    { key: "taste", label: "Taste", icon: "watchlist", was: ["settings-taste"], rows: [] },
    { key: "letterboxd", label: "Letterboxd", icon: "stub", was: ["settings-connections"],
      rows: ["profile-letterboxd", "profile-letterboxd-history", "profile-letterboxd-watchlist"] },
    { key: "alerts", label: "Alerts", icon: "bell", was: ["settings-notify", "notify-which"], rows: ["notify-searches"] },
    { key: "privacy", label: "Privacy", icon: "lock", was: ["settings-privacy"], rows: ["profile-sharing"] },
    { key: "account", label: "Account", icon: "key", was: ["settings-account"], rows: ["profile-discord", "me-calendar", "settings-changes"] },
  ],
};
// …and the one section that isn't a page of settings any more.
export const MOVED = { "settings-members": "/club?tab=members" };

// The page an address asks for: by its name, or by an old #row. None (null) is the front, with the list of them.
export function settingsPage({ pages }, search, hash = "") {
  const asked = new URLSearchParams(search).get("page"), row = hash.slice(1);
  return pages.find(p => p.key === asked) || (row && pages.find(p => p.was.includes(row) || p.rows.includes(row))) || null;
}
export const settingsPath = (set, page, row) => `${set.path}&page=${page}${row ? `#${row}` : ""}`;
