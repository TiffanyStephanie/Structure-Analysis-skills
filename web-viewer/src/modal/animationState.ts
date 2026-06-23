import type { AnimationSpeed, ModalDisplayState } from "./modalTypes";

export function playAnimation(state: ModalDisplayState): ModalDisplayState {
  if (state.isPlaying) {
    return state;
  }
  return { ...state, isPlaying: true };
}

export function pauseAnimation(state: ModalDisplayState): ModalDisplayState {
  if (!state.isPlaying) {
    return state;
  }
  return { ...state, isPlaying: false };
}

export function stopAnimation(state: ModalDisplayState): ModalDisplayState {
  return { ...state, isPlaying: false, phase: 0, animationPhaseRadians: 0 };
}

export function setAnimationSpeed(
  state: ModalDisplayState,
  speed: AnimationSpeed
): ModalDisplayState {
  return { ...state, speed };
}

export function setAnimationLoop(state: ModalDisplayState, loop: boolean): ModalDisplayState {
  return { ...state, loop };
}
