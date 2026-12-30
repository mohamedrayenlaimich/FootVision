import React from "react";

export default function FootballAttribution({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 text-[11px] text-slate-400 ${className}`}>
      <a
        href="https://5dollarfootballapi.com"
        target="_blank"
        rel="noopener noreferrer"
        className="underline decoration-slate-600 underline-offset-2 hover:text-emerald-300 transition-colors"
      >
        Football data by 5DollarFootballAPI
      </a>
    </span>
  );
}
