const CARD_ALIASES: Array<{ test: (name: string) => boolean; label: string }> = [
  { test: (name) => /internazionale|\binter\b/i.test(name), label: 'Inter' },
  { test: (name) => /napoli/i.test(name), label: 'Napoli' },
  { test: (name) => /ac milan|^milan$/i.test(name), label: 'Milan' },
];

export function displayTeamName(name: string): string {
  const alias = CARD_ALIASES.find((item) => item.test(name));
  if (alias) return alias.label;
  return name.replace(/\s+(FC|CF)$/i, '').trim() || name;
}

export function pickTeamName(name: string): string {
  const display = displayTeamName(name);
  return (
    display
      .replace(/\s+\d{4}\b/g, '')
      .replace(/\s+Calcio\b/gi, '')
      .replace(/\s+/g, ' ')
      .trim() || display
  );
}
