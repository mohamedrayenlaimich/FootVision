"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarDays, RefreshCw, AlertTriangle } from "lucide-react";
import { fetchTodayMatches, NormalizedMatch } from "@/lib/api/matches";
import { groupMatchesByLeague } from "@/lib/matchUtils";
import { formatLongDate, tunisDateString } from "@/lib/time";
import { MatchCardSkeleton } from "./MatchCard";
import { LeagueMatchGroups } from "./LeagueMatchGroups";
import StaleDataNotice from "./StaleDataNotice";

export default function TodayMatchesSection() {
  const [date, setDate] = useState<string>("");
  const [matches, setMatches] = useState<NormalizedMatch[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState<boolean>(false);
  const [staleReason, setStaleReason] = useState<string | null>(null);

  const load = useCallback(async (targetDate: string, initial: boolean) => {
    if (initial) setLoading(true);
    else setRefreshing(true);
    try {
      const data = await fetchTodayMatches(targetDate);
      setMatches(data.matches || []);
      setStale(Boolean(data.stale));
      setStaleReason(data.stale_reason ?? null);
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Today's matches are unavailable.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const today = tunisDateString();
    const timer = window.setTimeout(() => {
      setDate(today);
      load(today, true);
    }, 0);
    return () => clearTimeout(timer);
  }, [load]);

  const groups = useMemo(() => groupMatchesByLeague(matches), [matches]);

  return (
    <section id="today-matches" aria-labelledby="today-matches-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="today-matches-heading" className="text-lg font-bold text-slate-100 flex items-center gap-2">
            <CalendarDays className="w-5 h-5 text-emerald-400" aria-hidden="true" />
            Today&apos;s Matches
            {!loading && !error && (
              <span className="text-xs font-semibold text-slate-300 bg-[#121a23] border border-[#1e2a36] px-2 py-0.5 rounded-full">
                {matches.length}
              </span>
            )}
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            {date ? `${formatLongDate(date)} · ` : ""}Grouped by league, kickoff in Africa/Tunis.
          </p>
        </div>
        <button
          type="button"
          onClick={() => date && load(date, false)}
          disabled={loading || refreshing || !date}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-[#1e2a36] bg-[#0d131a] text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 text-xs font-semibold transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <MatchCardSkeleton key={i} />
          ))}
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-xl border border-red-500/30 bg-[#1a1013] p-4 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="flex items-center gap-3 text-sm text-red-200">
            <AlertTriangle className="w-5 h-5 text-red-400 flex-shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => date && load(date, true)}
            className="px-3 py-1.5 rounded-lg border border-red-400/40 text-red-200 hover:bg-red-500/10 text-xs font-semibold"
          >
            Retry
          </button>
        </div>
      ) : groups.length === 0 ? (
        <div className="flex flex-col gap-3">
          <StaleDataNotice stale={stale} reason={staleReason} />
          <div className="rounded-xl border border-[#1e2a36] bg-[#0d131a] py-10 px-4 text-center">
            <p className="text-sm font-semibold text-slate-200">No matches returned for today.</p>
            <p className="text-xs text-slate-400 mt-1">
              The configured provider has no fixtures for this date. Nothing is fabricated.
            </p>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          <StaleDataNotice stale={stale} reason={staleReason} />
          <LeagueMatchGroups groups={groups} />
        </div>
      )}
    </section>
  );
}
