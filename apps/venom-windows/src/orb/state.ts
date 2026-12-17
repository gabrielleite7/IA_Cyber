export type OrbState =
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "processing"
  | "researching"
  | "working"
  | "learning"
  | "error"
  | "warning"
  | "success"
  | "sleeping";

export const ORB_STATES: OrbState[] = [
  "idle",
  "listening",
  "thinking",
  "speaking",
  "processing",
  "researching",
  "working",
  "learning",
  "error",
  "warning",
  "success",
  "sleeping",
];

// Mapeia um estado → paleta HSL (base, highlight, rim).
export function paletteFor(state: OrbState): { base: number; glow: number; rim: number } {
  switch (state) {
    case "listening":
      return { base: 195, glow: 200, rim: 210 };
    case "thinking":
      return { base: 245, glow: 255, rim: 230 };
    case "speaking":
      return { base: 180, glow: 185, rim: 200 };
    case "processing":
    case "working":
      return { base: 215, glow: 220, rim: 230 };
    case "researching":
      return { base: 165, glow: 170, rim: 180 };
    case "learning":
      return { base: 145, glow: 155, rim: 180 };
    case "error":
      return { base: 0, glow: 10, rim: 20 };
    case "warning":
      return { base: 30, glow: 40, rim: 50 };
    case "success":
      return { base: 135, glow: 145, rim: 160 };
    case "sleeping":
      return { base: 260, glow: 265, rim: 270 };
    case "idle":
    default:
      return { base: 220, glow: 230, rim: 240 };
  }
}
