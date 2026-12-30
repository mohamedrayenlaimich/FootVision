"use client";

import React, { useState } from "react";
import { Trophy } from "lucide-react";
import { NormalizedMatch } from "@/lib/api/matches";
import { LeagueGroup } from "@/lib/matchUtils";
import { MatchCard } from "./MatchCard";

function GroupLeagueMark({ group }: { group: LeagueGroup }) {
  const [failed, setFailed] = useState(false);
  if (group.league.logo && !failed) {
    return (
      /* eslint-disable-next-line @next/next/no-img-element */
      <img
        src={group.league.logo}
        alt=""
        loading="lazy"
        className="w-4 h-4 object-contain"
        onError={() => setFailed(true)}
      />
    );
  }
  return <Trophy className="w-4 h-4 text-emerald-400" aria-hidden="true" />;
}

export function LeagueMatchGroups({ groups }: { groups: LeagueGroup[] }) {
  return (
    <div className="flex flex-col gap-6">
      {groups.map((group) => (
        <section key={group.key} aria-label={group.league.name}>
          <div className="flex items-center gap-2 mb-3">
            <GroupLeagueMark group={group} />
            <h3 className="text-sm font-bold text-slate-100 truncate">
              {group.league.name}
            </h3>
            <span className="text-[11px] font-medium text-slate-400 bg-[#121a23] border border-[#1e2a36] px-2 py-0.5 rounded-full">
              {group.matches.length} {group.matches.length === 1 ? "match" : "matches"}
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {group.matches.map((match) => (
              <MatchCard key={`${match.provider}-${match.id}`} match={match} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

export function MatchGrid({ matches }: { matches: NormalizedMatch[] }) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
      {matches.map((match) => (
        <MatchCard key={`${match.provider}-${match.id}`} match={match} />
      ))}
    </div>
  );
}
