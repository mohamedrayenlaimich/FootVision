"use client";

import React from "react";
import {
  Activity,
  Video,
  BarChart2,
  Sparkles,
  RefreshCw,
  Trophy,
  Wifi,
  WifiOff,
} from "lucide-react";

interface HeaderProps {
  activeTab: string;
  setActiveTab: (tab: string) => void;
  apiConnected: boolean;
  onRefreshApi: () => void;
}

const NAV_TABS = [
  { id: "home", label: "Home", icon: Trophy },
  { id: "analytics", label: "Analytics", icon: BarChart2 },
  { id: "video", label: "Video Processor", icon: Video },
  { id: "prediction", label: "AI Forecast", icon: Sparkles },
] as const;

export default function Header({ activeTab, setActiveTab, apiConnected, onRefreshApi }: HeaderProps) {
  const effectiveActive = activeTab === "matches" || activeTab === "calendar" ? "home" : activeTab;

  return (
    <header className="sticky top-0 z-50 border-b border-[#1a2530] bg-[#080d12]/95 backdrop-blur">
      <div className="max-w-7xl mx-auto px-4 md:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 flex-shrink-0">
          <div className="w-9 h-9 rounded-lg bg-emerald-500 flex items-center justify-center">
            <Activity className="w-5 h-5 text-slate-950" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-base font-bold tracking-tight leading-none text-slate-100">
              Foot<span className="text-emerald-400">Vision</span>
            </h1>
            <p className="text-[10px] text-slate-400 font-medium mt-0.5">
              Football Match Intelligence
            </p>
          </div>
        </div>

        <nav
          aria-label="Main navigation"
          className="flex items-center gap-1 bg-[#0d131a] p-1 rounded-xl border border-[#1e2a36] overflow-x-auto max-w-full"
        >
          {NAV_TABS.map(({ id, label, icon: Icon }) => {
            const isActive = effectiveActive === id;
            return (
              <button
                key={id}
                id={`tab-${id}`}
                type="button"
                onClick={() => setActiveTab(id)}
                aria-current={isActive ? "page" : undefined}
                title={label}
                className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold transition-colors whitespace-nowrap ${
                  isActive
                    ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/40"
                    : "text-slate-300 hover:text-slate-100 hover:bg-[#121a23] border border-transparent"
                }`}
              >
                <Icon className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="hidden md:inline">{label}</span>
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2 flex-shrink-0">
          <div
            className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-medium ${
              apiConnected
                ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                : "bg-red-500/10 border-red-500/30 text-red-300"
            }`}
          >
            {apiConnected ? (
              <Wifi className="w-3.5 h-3.5" aria-hidden="true" />
            ) : (
              <WifiOff className="w-3.5 h-3.5" aria-hidden="true" />
            )}
            <span>{apiConnected ? "API online" : "API offline"}</span>
            <button
              type="button"
              onClick={onRefreshApi}
              aria-label="Refresh API status"
              title="Refresh API status"
              className="ml-0.5 hover:text-white transition-colors"
            >
              <RefreshCw className="w-3 h-3" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
