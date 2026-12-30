"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Clock, Trophy, ChevronRight } from "lucide-react";
import { NormalizedMatch, NormalizedMatchTeam } from "@/lib/api/matches";
import { formatTunisKickoff } from "@/lib/time";

function TeamLogo({ team }: { team: NormalizedMatchTeam }) {
  const [failed, setFailed] = useState(false);
  const initials = (team.name || "?")
    .split(/\s+/)
    .map((word) => word[0])
    .join("")
    .slice(0, 3)
    .toUpperCase();

  if (team.logo && !failed) {
    return (
      <span className="w-9 h-9 rounded-lg bg-[#0a0f15] border border-[#1e2a36] flex items-center justify-center flex-shrink-0 overflow-hidden">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={team.logo}
          alt=""
          loading="lazy"
          className="w-7 h-7 object-contain"
          onError={() => setFailed(true)}
        />
      </span>
    );
  }

  return (
    <span
      aria-hidden="true"
      className="w-9 h-9 rounded-lg bg-[#0a0f15] border border-[#1e2a36] flex items-center justify-center flex-shrink-0 text-[10px] font-bold text-slate-300"
    >
      {initials}
    </span>
  );
}

function LeagueMark({ league }: { league: NormalizedMatch["league"] }) {
  const [failed, setFailed] = useState(false);
  if (league.logo && !failed) {
    return (
      /* eslint-disable-next-line @next/next/no-img-element */
      <img
        src={league.logo}
        alt=""
        loading="lazy"
        className="w-3.5 h-3.5 object-contain flex-shrink-0"
        onError={() => setFailed(true)}
      />
    );
  }
  return <Trophy className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" aria-hidden="true" />;
}

function StatusBadge({ match }: { match: NormalizedMatch }) {
  const label = (match.status_label || match.status || "NS").toUpperCase();
  const minute = typeof match.minute === "number" ? match.minute : null;

  if (label === "LIVE") {
    return (
      <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-500/15 border border-emerald-500/40 text-emerald-300">
        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-live-blip" aria-hidden="true" />
        LIVE{minute !== null ? ` ${minute}'` : ""}
      </span>
    );
  }
  if (label === "FT") {
    return (
      <span className="px-2 py-0.5 rounded-md text-[11px] font-bold bg-slate-700/40 border border-slate-600/60 text-slate-200">
        FT
      </span>
    );
  }
  if (label === "NS") {
    return (
      <span className="px-2 py-0.5 rounded-md text-[11px] font-bold bg-sky-500/10 border border-sky-500/30 text-sky-300">
        NS
      </span>
    );
  }
  return (
    <span className="px-2 py-0.5 rounded-md text-[11px] font-bold bg-slate-700/40 border border-slate-600/60 text-slate-200">
      {label}
    </span>
  );
}

export function MatchCard({ match }: { match: NormalizedMatch }) {
  const label = (match.status_label || "").toUpperCase();
  const isLive = label === "LIVE";
  const isFinished = label === "FT";
  const hasScore =
    typeof match.score?.home === "number" && typeof match.score?.away === "number";
  const showScore = (isLive || isFinished) && hasScore;
  const kickoffTime = match.kickoff_tunis || formatTunisKickoff(match.kickoff, "--:--");

  return (
    <Link
      href={`/matches/${match.id}`}
      aria-label={`${match.home_team.name} vs ${match.away_team.name}, view match details`}
      className="group block rounded-xl border border-[#1e2a36] bg-[#0d131a] p-4 hover:border-emerald-500/50 hover:bg-[#101821] transition-colors animate-fade-in"
    >
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-1.5 min-w-0">
          <LeagueMark league={match.league} />
          <span className="text-xs font-medium text-slate-300 truncate">
            {match.league?.name || "Football"}
          </span>
          {match.league?.round && (
            <span className="text-[11px] text-slate-500 truncate hidden sm:inline">
              · {match.league.round}
            </span>
          )}
        </div>
        <StatusBadge match={match} />
      </div>

      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 flex-1 min-w-0">
          <TeamLogo team={match.home_team} />
          <span className="text-sm font-semibold text-slate-100 truncate">
            {match.home_team.name}
          </span>
        </div>

        <div className="min-w-[72px] text-center flex-shrink-0">
          {showScore ? (
            <div
              className={`text-xl font-bold tabular-nums ${isLive ? "text-emerald-300" : "text-slate-100"}`}
              aria-label={`Score ${match.score.home} to ${match.score.away}`}
            >
              {match.score.home} <span className="text-slate-500 font-normal">-</span> {match.score.away}
            </div>
          ) : (
            <div className="text-sm font-bold text-slate-200 tabular-nums">
              {kickoffTime}
            </div>
          )}
          <div className="text-[10px] font-medium text-slate-400">
            {showScore ? kickoffTime : "Tunis time"}
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 flex-1 min-w-0">
          <span className="text-sm font-semibold text-slate-100 truncate text-right">
            {match.away_team.name}
          </span>
          <TeamLogo team={match.away_team} />
        </div>
      </div>

      <div className="mt-3 pt-2.5 border-t border-[#1a2530] flex items-center justify-between gap-2 text-[11px] text-slate-400">
        <span className="inline-flex items-center gap-1.5 min-w-0">
          <Clock className="w-3 h-3 flex-shrink-0" aria-hidden="true" />
          <span className="tabular-nums">{kickoffTime}</span>
          <span className="text-slate-500">Tunis (UTC+1)</span>
        </span>
        <span className="inline-flex items-center gap-1 font-semibold text-emerald-400 group-hover:text-emerald-300">
          Details
          <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
        </span>
      </div>
    </Link>
  );
}

export function MatchCardSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="rounded-xl border border-[#1e2a36] bg-[#0d131a] p-4 flex flex-col gap-3"
    >
      <div className="flex items-center justify-between">
        <div className="h-3 w-28 rounded animate-shimmer" />
        <div className="h-5 w-14 rounded animate-shimmer" />
      </div>
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 flex-1">
          <div className="w-9 h-9 rounded-lg animate-shimmer" />
          <div className="h-4 w-24 rounded animate-shimmer" />
        </div>
        <div className="h-7 w-16 rounded animate-shimmer" />
        <div className="flex items-center justify-end gap-2.5 flex-1">
          <div className="h-4 w-24 rounded animate-shimmer" />
          <div className="w-9 h-9 rounded-lg animate-shimmer" />
        </div>
      </div>
      <div className="pt-2.5 border-t border-[#1a2530] flex items-center justify-between">
        <div className="h-3 w-32 rounded animate-shimmer" />
        <div className="h-3 w-16 rounded animate-shimmer" />
      </div>
    </div>
  );
}
