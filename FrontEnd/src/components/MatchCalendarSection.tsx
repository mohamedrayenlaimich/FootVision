"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  CalendarRange,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  AlertTriangle,
  Calendar,
} from "lucide-react";
import { fetchMatchesCalendar, NormalizedMatch } from "@/lib/api/matches";
import { groupMatchesByLeague } from "@/lib/matchUtils";
import {
  addDays,
  dayNumber,
  formatLongDate,
  formatMonthShort,
  formatWeekdayShort,
  startOfWeek,
  tunisDateString,
} from "@/lib/time";
import { MatchCardSkeleton } from "./MatchCard";
import { LeagueMatchGroups } from "./LeagueMatchGroups";
import StaleDataNotice from "./StaleDataNotice";

export default function MatchCalendarSection() {
  const [today, setToday] = useState<string>("");
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [weekMatches, setWeekMatches] = useState<NormalizedMatch[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState<boolean>(false);
  const [staleReason, setStaleReason] = useState<string | null>(null);

  useEffect(() => {
    const now = tunisDateString();
    const timer = window.setTimeout(() => {
      setToday(now);
      setSelectedDate(now);
    }, 0);
    return () => clearTimeout(timer);
  }, []);

  const weekStart = useMemo(() => (selectedDate ? startOfWeek(selectedDate) : ""), [selectedDate]);
  const weekEnd = useMemo(() => (weekStart ? addDays(weekStart, 6) : ""), [weekStart]);

  const load = useCallback(
    async (from: string, to: string, initial: boolean) => {
      if (initial) setLoading(true);
      else setRefreshing(true);
      try {
        const data = await fetchMatchesCalendar(from, to);
        setWeekMatches(data.matches || []);
        setStale(Boolean(data.stale));
        setStaleReason(data.stale_reason ?? null);
        setError(null);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Match calendar is unavailable.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!weekStart || !weekEnd) return;
    const timer = window.setTimeout(() => load(weekStart, weekEnd, true), 0);
    return () => clearTimeout(timer);
  }, [weekStart, weekEnd, load]);

  const weekDays = useMemo(
    () => (weekStart ? Array.from({ length: 7 }, (_, i) => addDays(weekStart, i)) : []),
    [weekStart]
  );

  const countsByDate = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const match of weekMatches) {
      counts[match.match_date] = (counts[match.match_date] || 0) + 1;
    }
    return counts;
  }, [weekMatches]);

  const dayMatches = useMemo(
    () => weekMatches.filter((match) => match.match_date === selectedDate),
    [weekMatches, selectedDate]
  );

  const groups = useMemo(() => groupMatchesByLeague(dayMatches), [dayMatches]);

  return (
    <section id="match-calendar" aria-labelledby="match-calendar-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="match-calendar-heading" className="text-lg font-bold text-slate-100 flex items-center gap-2">
            <CalendarRange className="w-5 h-5 text-emerald-400" aria-hidden="true" />
            Calendar
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Pick a date or browse the week strip. Range limited to 7 days, times in Africa/Tunis.
          </p>
        </div>
        <button
          type="button"
          onClick={() => weekStart && weekEnd && load(weekStart, weekEnd, false)}
          disabled={loading || refreshing || !weekStart}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-[#1e2a36] bg-[#0d131a] text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 text-xs font-semibold transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      <div className="rounded-xl border border-[#1e2a36] bg-[#0d131a] p-4 flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => selectedDate && setSelectedDate(addDays(selectedDate, -1))}
              aria-label="Previous day"
              className="p-2 rounded-lg border border-[#1e2a36] bg-[#101821] text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 transition-colors"
            >
              <ChevronLeft className="w-4 h-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => selectedDate && setSelectedDate(addDays(selectedDate, 1))}
              aria-label="Next day"
              className="p-2 rounded-lg border border-[#1e2a36] bg-[#101821] text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 transition-colors"
            >
              <ChevronRight className="w-4 h-4" aria-hidden="true" />
            </button>
            <label htmlFor="calendar-date-picker" className="sr-only">
              Choose date
            </label>
            <input
              id="calendar-date-picker"
              type="date"
              value={selectedDate}
              onChange={(event) => {
                if (event.target.value) setSelectedDate(event.target.value);
              }}
              className="bg-[#101821] text-slate-100 border border-[#1e2a36] rounded-lg px-3 py-2 text-xs focus:outline-none focus:border-emerald-500"
            />
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-400 hidden sm:inline">Selected:</span>
            <span className="text-xs font-semibold text-slate-100">
              {selectedDate ? formatLongDate(selectedDate) : "Loading..."}
            </span>
            {today && selectedDate !== today && (
              <button
                type="button"
                onClick={() => setSelectedDate(today)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 text-emerald-300 text-xs font-semibold hover:bg-emerald-500/20 transition-colors"
              >
                <Calendar className="w-3.5 h-3.5" aria-hidden="true" />
                Today
              </button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-7 gap-1.5 sm:gap-2" role="group" aria-label="Week dates">
          {weekDays.map((day) => {
            const isSelected = day === selectedDate;
            const isToday = day === today;
            const count = countsByDate[day] || 0;
            const [, , dayNum] = day.split("-");
            return (
              <button
                key={day}
                type="button"
                onClick={() => setSelectedDate(day)}
                aria-pressed={isSelected}
                aria-label={`${formatLongDate(day)}, ${count} ${count === 1 ? "match" : "matches"}`}
                className={`flex flex-col items-center gap-0.5 rounded-lg border px-1 py-2 transition-colors ${
                  isSelected
                    ? "bg-emerald-500 border-emerald-400 text-slate-950"
                    : "bg-[#101821] border-[#1e2a36] text-slate-200 hover:border-emerald-500/50"
                }`}
              >
                <span
                  className={`text-[10px] font-semibold uppercase tracking-wide ${
                    isSelected ? "text-slate-900" : "text-slate-400"
                  }`}
                >
                  {formatWeekdayShort(day)}
                </span>
                <span className="text-base font-bold tabular-nums leading-none">{dayNumber(day)}</span>
                <span
                  className={`text-[10px] leading-none ${
                    isSelected ? "text-slate-900" : "text-slate-400"
                  }`}
                >
                  {formatMonthShort(day)}
                </span>
                <span
                  className={`mt-0.5 text-[10px] font-bold tabular-nums ${
                    isSelected ? "text-slate-900" : count > 0 ? "text-emerald-300" : "text-slate-500"
                  }`}
                >
                  {isToday ? "Today" : dayNum && count > 0 ? count : "·"}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {loading || !selectedDate ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {Array.from({ length: 3 }).map((_, i) => (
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
            onClick={() => weekStart && weekEnd && load(weekStart, weekEnd, true)}
            className="px-3 py-1.5 rounded-lg border border-red-400/40 text-red-200 hover:bg-red-500/10 text-xs font-semibold"
          >
            Retry
          </button>
        </div>
      ) : groups.length === 0 ? (
        <div className="flex flex-col gap-3">
          <StaleDataNotice stale={stale} reason={staleReason} />
          <div className="rounded-xl border border-[#1e2a36] bg-[#0d131a] py-10 px-4 text-center">
            <p className="text-sm font-semibold text-slate-200">
              No matches returned for {selectedDate ? formatLongDate(selectedDate) : "this date"}.
            </p>
            <p className="text-xs text-slate-400 mt-1">
              Try another day in the week strip. Empty provider results are shown honestly.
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
