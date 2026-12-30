import { NormalizedMatch } from "@/lib/api/matches";

export interface LeagueGroup {
  key: string;
  league: NormalizedMatch["league"];
  matches: NormalizedMatch[];
}

export function groupMatchesByLeague(matches: NormalizedMatch[]): LeagueGroup[] {
  const groups = new Map<string, LeagueGroup>();
  for (const match of matches) {
    const key = String(match.league?.id ?? match.league?.name ?? "unknown");
    const existing = groups.get(key);
    if (existing) {
      existing.matches.push(match);
    } else {
      groups.set(key, {
        key,
        league: match.league || { name: "Football" },
        matches: [match],
      });
    }
  }
  return Array.from(groups.values())
    .map((group) => ({
      ...group,
      matches: [...group.matches].sort((a, b) => (a.kickoff || "").localeCompare(b.kickoff || "")),
    }))
    .sort((a, b) => a.league.name.localeCompare(b.league.name));
}
