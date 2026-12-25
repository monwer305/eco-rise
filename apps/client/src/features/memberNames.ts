// Telling people apart by what's shown of them: someone without a name, or whose name I don't
// see, is "A member"; whoever would read the same gets a number, in the order given. Every place
// that shows them in the same order shows the same number.

/** Two names with the same one look the same: invisible characters and spacing don't count. */
const looks = (name: string) => name.normalize("NFKC").replace(/\p{Cf}/gu, "").replace(/\s+/g, " ").trim();

export function distinctNames(people: readonly { name: string | null }[]): string[] {
  const names = people.map((person) => person.name ?? "A member");
  // Someone may really be called "Tom (1)": nobody else gets that number.
  const taken = new Set(names.map(looks));
  const seen = new Map<string, number>();
  return names.map((name) => {
    const look = looks(name);
    if (names.filter((other) => looks(other) === look).length === 1) return name;
    let number = seen.get(look) ?? 0;
    do number += 1;
    while (taken.has(`${look} (${String(number)})`));
    seen.set(look, number);
    return `${name} (${String(number)})`;
  });
}
