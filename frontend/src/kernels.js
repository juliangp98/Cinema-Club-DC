// Where kernels come from (kernels.PARTS on the server), in the order they're
// shown — one list for the leaderboard's bars, Play and members' pages.
export const KERNEL_PARTS = [
  { key: "polls", label: "polls" },
  { key: "going_out", label: "going out" },
  { key: "trivia", label: "trivia" },
  { key: "bingo", label: "bingo" },
  { key: "games", label: "games" },
  { key: "challenges", label: "challenges" },
  { key: "members", label: "from members" },
  { key: "admin", label: "from a club admin" },
  { key: "starter", label: "to start with" },
];
// Shown only when there are some.
export const OPTIONAL_PARTS = ["trivia", "bingo", "games", "challenges", "admin", "starter"];

// "polls 2 · going out 10 · from members 1" — the OPTIONAL_PARTS only when there are some.
export const kernelParts = breakdown => KERNEL_PARTS
  .filter(({ key }) => !OPTIONAL_PARTS.includes(key) || breakdown[key])
  .map(({ key, label }) => `${label} ${breakdown[key]}`).join(" · ");
