// Telling people apart by what's shown of them: someone without a name, or whose name I don't
// see, is "A member"; whoever would read the same gets a number, in the order given. Every place
// that shows them in the same order shows the same number.
export function distinctNames(people: readonly { name: string | null }[]): string[] {
  const names = people.map((person) => person.name ?? "A member");
  const seen = new Map<string, number>();
  return names.map((name) => {
    if (names.filter((other) => other === name).length === 1) return name;
    const number = (seen.get(name) ?? 0) + 1;
    seen.set(name, number);
    return `${name} (${String(number)})`;
  });
}
