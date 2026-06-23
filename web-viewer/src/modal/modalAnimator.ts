import { advanceAnimationPhase } from "./animationClock";
import type { ModalDisplayState } from "./modalTypes";

export interface ModalAnimatorUpdate {
  state: ModalDisplayState;
  changed: boolean;
}

export class ModalAnimator {
  private lastTimestampMs: number | undefined;
  private readonly visibilityProvider: () => boolean;

  constructor(visibilityProvider: () => boolean = () => !document.hidden) {
    this.visibilityProvider = visibilityProvider;
  }

  resetClock(): void {
    this.lastTimestampMs = undefined;
  }

  update(timestampMs: number, state: ModalDisplayState, modalActive: boolean): ModalAnimatorUpdate {
    if (!modalActive || !state.isPlaying || !this.visibilityProvider()) {
      this.resetClock();
      return { state, changed: false };
    }

    if (this.lastTimestampMs === undefined) {
      this.lastTimestampMs = timestampMs;
      return { state, changed: false };
    }

    const deltaMs = Math.max(0, timestampMs - this.lastTimestampMs);
    this.lastTimestampMs = timestampMs;
    const advanced = advanceAnimationPhase(
      state.animationPhaseRadians,
      deltaMs,
      state.speed,
      state.loop
    );
    const nextState: ModalDisplayState = {
      ...state,
      isPlaying: advanced.completed ? false : state.isPlaying,
      phase: 0,
      animationPhaseRadians: advanced.phaseRadians
    };

    return { state: nextState, changed: deltaMs > 0 };
  }
}
