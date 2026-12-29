export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

function positiveIntEnv(name: string, fallback: number): number {
  const parsed = Number(process.env[name]);
  return Number.isFinite(parsed) && parsed > 0 ? Math.floor(parsed) : fallback;
}

export const MAX_UPLOAD_SIZE_MB = positiveIntEnv("NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB", 20);
export const MAX_VIDEO_DURATION_SECONDS = positiveIntEnv(
  "NEXT_PUBLIC_MAX_VIDEO_DURATION_SECONDS",
  30
);
export const DEFAULT_FRAME_STRIDE = positiveIntEnv("NEXT_PUBLIC_DEFAULT_FRAME_STRIDE", 3);
