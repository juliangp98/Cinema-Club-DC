// "You, Bo and 2 more": people by name, you first. `most`: how many before the
// rest are a number. `you`: how you're said ("You" at the start of a line).
export function people(users, me, { most = 4, you = "you" } = {}) {
  const names = [...users.filter(u => u.id === me).map(() => you), ...users.filter(u => u.id !== me).map(u => u.name)];
  const some = names.length > most ? [...names.slice(0, most - 1), `${names.length - most + 1} more`] : names;
  return some.length > 1 ? `${some.slice(0, -1).join(", ")} and ${some.at(-1)}` : some[0] || "";
}

const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
export const inWords = n => WORDS[n] || String(n);
export const count = (n, thing) => `${n} ${thing}${n === 1 ? "" : "s"}`;
export const capitalize = text => text.charAt(0).toUpperCase() + text.slice(1);
