"use client";

import React, { useState, useEffect } from "react";
import Header from "@/components/Header";
import VideoProcessor from "@/components/VideoProcessor";
import PredictionPanel from "@/components/PredictionPanel";
import LiveMatchAnalytics from "@/components/LiveMatchAnalytics";
import LiveMatchesSection from "@/components/LiveMatchesSection";
import TodayMatchesSection from "@/components/TodayMatchesSection";
import MatchCalendarSection from "@/components/MatchCalendarSection";
import FootballAttribution from "@/components/FootballAttribution";
import { API_BASE_URL } from "@/lib/api/config";
import {
  Activity,
  ArrowRight,
  BarChart2,
  CalendarDays,
  Radio,
  Sparkles,
  Trophy,
  Video,
} from "lucide-react";

const VALID_TABS = ["home", "analytics", "video", "prediction"];

function normalizeHashTab(hash: string): string | null {
  if (hash === "matches" || hash === "calendar" || hash === "home") return "home";
  if (VALID_TABS.includes(hash)) return hash;
  return null;
}

export default function Home() {
  const [activeTab, setActiveTabState] = useState<string>("home");
  const [apiConnected, setApiConnected] = useState<boolean>(false);

  const setActiveTab = (tab: string) => {
    setActiveTabState(tab);
    if (typeof window !== "undefined") window.history.replaceState(null, "", `#${tab}`);
  };

  useEffect(() => {
    const applyHash = () => {
      const hash = window.location.hash.replace("#", "");
      const tab = normalizeHashTab(hash);
      if (tab) setActiveTabState(tab);
    };
    applyHash();
    window.addEventListener("hashchange", applyHash);
    return () => window.removeEventListener("hashchange", applyHash);
  }, []);

  const checkApiConnection = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/health`, { method: "GET" });
      setApiConnected(res.ok);
    } catch {
      setApiConnected(false);
    }
  };

  useEffect(() => {
    let apiInterval: ReturnType<typeof setInterval> | undefined;

    const start = () => {
      checkApiConnection();
      apiInterval = setInterval(checkApiConnection, 15000);
    };
    const stop = () => {
      clearInterval(apiInterval);
    };
    const onVisibility = () => {
      stop();
      if (document.visibilityState === "visible") start();
    };

    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  return (
    <div className="min-h-screen flex flex-col bg-[#070b0f]">
      <Header
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        apiConnected={apiConnected}
        onRefreshApi={checkApiConnection}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 md:px-6 py-6 flex flex-col gap-8">
        <section
          aria-labelledby="home-hero-heading"
          className="rounded-2xl border border-[#1e2a36] bg-[#0d131a] p-6 md:p-8"
        >
          <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6">
            <div className="max-w-2xl">
              <span className="inline-flex items-center gap-2 text-xs font-semibold text-emerald-300 mb-3">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" aria-hidden="true" />
                Live matches · Today · Calendar · Africa/Tunis
              </span>
              <h2 id="home-hero-heading" className="text-2xl md:text-3xl font-bold text-slate-100 leading-tight">
                Football match data without invented scores.
              </h2>
              <p className="text-sm text-slate-300 leading-relaxed mt-3">
                Follow in-play matches, today&apos;s fixtures by league, and the week calendar.
                Every score and kickoff comes from a configured provider; missing keys or rate
                limits show an honest empty or error state.
              </p>
              <div className="flex flex-wrap items-center gap-2 mt-5">
                <a
                  href="#live-now"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold transition-colors"
                >
                  <Radio className="w-3.5 h-3.5" aria-hidden="true" />
                  Live Now
                </a>
                <a
                  href="#today-matches"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-[#1e2a36] bg-[#101821] hover:border-emerald-500/50 text-slate-200 text-xs font-semibold transition-colors"
                >
                  <Trophy className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                  Today&apos;s Matches
                </a>
                <a
                  href="#match-calendar"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-[#1e2a36] bg-[#101821] hover:border-emerald-500/50 text-slate-200 text-xs font-semibold transition-colors"
                >
                  <CalendarDays className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                  Calendar
                </a>
              </div>
            </div>

            <div className="flex flex-wrap gap-2 lg:justify-end">
              <button
                type="button"
                onClick={() => setActiveTab("video")}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-[#1e2a36] bg-[#101821] hover:border-emerald-500/50 text-slate-200 text-xs font-semibold transition-colors"
              >
                <Video className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                Video Processor
                <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("analytics")}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-[#1e2a36] bg-[#101821] hover:border-emerald-500/50 text-slate-200 text-xs font-semibold transition-colors"
              >
                <BarChart2 className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                Match Analytics
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("prediction")}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-[#1e2a36] bg-[#101821] hover:border-emerald-500/50 text-slate-200 text-xs font-semibold transition-colors"
              >
                <Sparkles className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                AI Forecast
              </button>
            </div>
          </div>
        </section>

        {activeTab === "home" && (
          <div className="flex flex-col gap-10">
            <LiveMatchesSection />
            <TodayMatchesSection />
            <MatchCalendarSection />
            <div className="flex justify-end border-t border-[#1a2530] pt-4">
              <FootballAttribution />
            </div>
          </div>
        )}

        {activeTab === "analytics" && (
          <div className="animate-slide-in-up">
            <LiveMatchAnalytics />
          </div>
        )}

        {activeTab === "video" && (
          <div className="animate-slide-in-up flex flex-col gap-6">
            <VideoProcessor />
          </div>
        )}

        {activeTab === "prediction" && (
          <div className="animate-slide-in-up flex flex-col gap-6">
            <PredictionPanel />
          </div>
        )}
      </main>

      <footer className="border-t border-[#1a2530] py-5 px-6">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-md bg-emerald-500 flex items-center justify-center">
              <Activity className="w-3 h-3 text-slate-950" aria-hidden="true" />
            </span>
            <span>FootVision AI · Football match intelligence</span>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-3 text-slate-400">
            <span>YOLOv8 �� ByteTrack �� Poisson demo</span>
            <span aria-hidden="true">��</span>
            <FootballAttribution />
          </div>
        </div>
      </footer>
    </div>
  );
}
