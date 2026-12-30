import React from "react";
import { AlertTriangle } from "lucide-react";

export default function StaleDataNotice({
  stale,
  reason,
}: {
  stale?: boolean;
  reason?: string | null;
}) {
  if (!stale) return null;

  const detail =
    reason === "rate_limit"
      ? "The live provider rate limit was reached."
      : "The live provider is temporarily unavailable.";

  return (
    <div
      role="status"
      className="rounded-lg border border-amber-500/30 bg-[#1a1710] px-3 py-2 flex items-start gap-2 text-xs text-amber-200"
    >
      <AlertTriangle className="w-4 h-4 text-amber-400 flex-shrink-0 mt-0.5" aria-hidden="true" />
      <span>
        Showing cached match data from the last successful update. {detail} Values may be out of
        date.
      </span>
    </div>
  );
}
