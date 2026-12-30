"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Radio, RefreshCw, AlertTriangle } from "lucide-react";
import { fetchLiveMatches, NormalizedMatch } from "@/lib/api/matches";
import { MatchCardSkeleton } from "./MatchCard";
import { MatchGrid } from "./LeagueMatchGroups";
import StaleDataNotice from "./StaleDataNotice";

export default function LiveMatchesSection() {
  const [matches, setMatches] = useState<NormalizedMatch[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState<boolean>(false);
  const [staleReason, setStaleReason] = useState<string | null>(null);

  const load = useCallback(async (initial: boolean) => {
    if (initial) setLoading(true);
    else setRefreshing(true);
    try {
      const data = await fetchLiveMatches();
      setMatches(data.matches || []);
      setStale(Boolean(data.stale));
      setStaleReason(data.stale_reason ?? null);
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Live matches are unavailable.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const initialTimer = window.setTimeout(() => load(true), 0);
    let interval: ReturnType<typeof setInterval> | undefined;

    const start = () => {
      clearInterval(interval);
      interval = setInterval(() => load(false), 60000);
    };
    const stop = () => clearInterval(interval);
    const onVisibility = () => {
      stop();
      if (document.visibilityState === "visible") {
        load(false);
        start();
      }
    };

    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearTimeout(initialTimer);
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [load]);

  return (
    <section id="live-now" aria-labelledby="live-now-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="live-now-heading" className="text-lg font-bold text-slate-100 flex items-center gap-2">
            <Radio className="w-5 h-5 text-emerald-400" aria-hidden="true" />
            Live Now
            {!loading && !error && (
              <span className="text-xs font-semibold text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 px-2 py-0.5 rounded-full">
                {matches.length}
              </span>
            )}
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            In-play matches with minute and score when the provider supplies it. Times in Africa/Tunis.
          </p>
        </div>
        <button
          type="button"
          onClick={() => load(false)}
          disabled={loading || refreshing}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-[#1e2a36] bg-[#0d131a] text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 text-xs font-semibold transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <MatchCardSkeleton key={i} />
          ))}
        </div>
      ) : error && matches.length === 0 ? (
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
            onClick={() => load(true)}
            className="px-3 py-1.5 rounded-lg border border-red-400/40 text-red-200 hover:bg-red-500/10 text-xs font-semibold"
          >
            Retry
          </button>
        </div>
      ) : (
        <>
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-amber-500/30 bg-[#1a1710] px-3 py-2 flex items-center justify-between gap-2 text-xs text-amber-200"
            >
              <span>Could not refresh live matches: {error}</span>
              <button type="button" onClick={() => load(false)} className="font-semibold underline">
                Retry
              </button>
            </div>
          )}
          <StaleDataNotice stale={stale} reason={staleReason} />
          {matches.length === 0 ? (
            <div className="rounded-xl border border-[#1e2a36] bg-[#0d131a] py-10 px-4 text-center">
              <p className="text-sm font-semibold text-slate-200">No matches are live right now.</p>
              <p className="text-xs text-slate-400 mt-1">
                This is the honest state from the configured provider. Live scores are never invented.
              </p>
            </div>
          ) : (
            <MatchGrid matches={matches} />
          )}
        </>
      )}
    </section>
  );
}
