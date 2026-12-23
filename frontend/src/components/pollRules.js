// How a poll's picks become points: the site's words for backend/poll_rules.py
// (each mode's settings, with the same defaults).
export const TIERS = ["Hunch", "Likely", "Lock"];
export const LOCK = 3;                                 // a tier is sent as 1, 2 or 3
export const MAX_POINTS = 10;
export const MAX_LOCKS = 40;
export const DEFAULT_RULES = {
  none: {},
  single: { points: [1], wrong: false },
  ranked: { points: [3, 2, 1], wrong: false },
  confidence: { wrong: true },
  tiers: { points: [1, 2, 4], locks: 5, wrong: false },
};
// How sure a member is, two ways: the scoring picker shows one "Confidence" with these under it.
export const CONFIDENCE = { tiers: "Basic", confidence: "Advanced" };
export const CONFIDENCE_HINTS = { tiers: TIERS.join(", "), confidence: "1 to 10" };
export const rulesOf = poll => poll.rules || DEFAULT_RULES[poll.scoring_mode] || {};

// The mode in a few words, for a poll's facts.
export function scoringLabel(poll) {
  const { points = [1] } = rulesOf(poll);
  return { none: "Plain vote", single: `${points[0]} 🍿 per correct pick`, ranked: "Ranked top 3",
           confidence: "Confidence, 1 to 10", tiers: "Confidence" }[poll.scoring_mode] || "";
}

// The rules in a sentence or two.
export function rulesText(mode, rules) {
  if (mode === "none") return "Just a vote, nothing scored.";
  const p = rules.points || [];
  const right = {
    single: `A right pick earns ${p[0]} 🍿.`,
    ranked: `A right 1st, 2nd or 3rd choice earns ${p[0]}, ${p[1]} or ${p[2]} 🍿.`,
    confidence: "Stake 1 to 10 🍿 on each pick; a right one earns them.",
    tiers: `Call each pick a Hunch (${p[0]} 🍿), Likely (${p[1]}) or a Lock (${p[2]}).${
      rules.locks == null ? "" : rules.locks === 0 ? " No Locks in this one." : ` ${rules.locks} Lock${rules.locks === 1 ? "" : "s"} each.`}`,
  }[mode];
  const lost = { single: "the same", ranked: "your 1st choice's points", confidence: "what you staked", tiers: "what you called it for" }[mode];
  return `${right} A wrong pick costs ${rules.wrong ? lost : "nothing"}.`;
}

// What one pick is worth.
export const worth = (mode, rules, vote) => (mode === "confidence" ? vote.confidence || 1
  : mode === "tiers" ? rules.points[(vote.confidence || 1) - 1] : (rules.points || [0])[0]);
