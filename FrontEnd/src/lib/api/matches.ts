import { API_BASE_URL } from "./config";

export interface NormalizedMatchTeam {
  id?: number | string | null;
  name: string;
  logo?: string | null;
}

export interface NormalizedMatchLeague {
  id?: number | string | null;
  name: string;
  logo?: string | null;
  round?: string | null;
}

export interface NormalizedMatch {
  id: number | string;
  provider: string;
  kickoff: string;
  kickoff_tunis: string;
  match_date: string;
  status: string;
  status_label: string;
  minute?: number | null;
  league: NormalizedMatchLeague;
  home_team: NormalizedMatchTeam;
  away_team: NormalizedMatchTeam;
  score: {
    home?: number | null;
    away?: number | null;
  };
}

export interface MatchesResponse {
  timezone: string;
  count: number;
  provider?: string | null;
  date?: string;
  from?: string;
  to?: string;
  stale?: boolean;
  stale_reason?: string | null;
  attribution?: string;
  matches: NormalizedMatch[];
}

async function parseMatchesResponse(res: Response, fallback: string): Promise<MatchesResponse> {
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: fallback }));
    const detail = typeof errorData?.detail === "string" ? errorData.detail : fallback;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res.json();
}

export async function fetchTodayMatches(date?: string): Promise<MatchesResponse> {
  const query = date ? `?date=${encodeURIComponent(date)}` : "";
  const res = await fetch(`${API_BASE_URL}/matches/today${query}`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
  });
  return parseMatchesResponse(res, "Today's matches are unavailable.");
}

export async function fetchLiveMatches(): Promise<MatchesResponse> {
  const res = await fetch(`${API_BASE_URL}/matches/live`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
  });
  return parseMatchesResponse(res, "Live matches are unavailable.");
}

export async function fetchMatchesCalendar(from: string, to: string): Promise<MatchesResponse> {
  const query = new URLSearchParams({ from, to });
  const res = await fetch(`${API_BASE_URL}/matches/calendar?${query.toString()}`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
  });
  return parseMatchesResponse(res, "Match calendar is unavailable.");
}
