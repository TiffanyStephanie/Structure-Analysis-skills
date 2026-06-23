import type { AnimationSpeed } from "./modalTypes";

export const BASE_ANIMATION_PERIOD_SECONDS = 2;
export const BASE_ANIMATION_PERIOD_MS = BASE_ANIMATION_PERIOD_SECONDS * 1000;
export const FULL_CYCLE_RADIANS = Math.PI * 2;

export function displayPeriodSeconds(speed: AnimationSpeed): number {
  return BASE_ANIMATION_PERIOD_SECONDS / speed;
}

export function advanceAnimationPhase(
  phaseRadians: number,
  deltaMs: number,
  speed: AnimationSpeed,
  loop: boolean
): { phaseRadians: number; completed: boolean } {
  const nextPhase = phaseRadians + (FULL_CYCLE_RADIANS * speed * deltaMs) / BASE_ANIMATION_PERIOD_MS;
  if (loop) {
    return { phaseRadians: nextPhase % FULL_CYCLE_RADIANS, completed: false };
  }
  if (nextPhase >= FULL_CYCLE_RADIANS) {
    return { phaseRadians: 0, completed: true };
  }
  return { phaseRadians: nextPhase, completed: false };
}

export function phaseForStaticSelection(phase: -1 | 0 | 1): number {
  if (phase === 1) {
    return Math.PI / 2;
  }
  if (phase === -1) {
    return (Math.PI * 3) / 2;
  }
  return 0;
}
