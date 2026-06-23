import { displayPeriodSeconds } from "../modal/animationClock";
import type { AnimationSpeed } from "../modal/modalTypes";

export interface ModalAnimationControlCallbacks {
  onPlay: () => void;
  onPause: () => void;
  onStop: () => void;
  onLoop: (enabled: boolean) => void;
  onSpeed: (speed: AnimationSpeed) => void;
}

export interface ModalAnimationControls {
  element: HTMLElement;
  setPlaying: (playing: boolean) => void;
  setSpeed: (speed: AnimationSpeed) => void;
  setLoop: (loop: boolean) => void;
}

function button(label: string, onClick: () => void): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.addEventListener("click", onClick);
  return element;
}

export function createModalAnimationControls(
  callbacks: ModalAnimationControlCallbacks
): ModalAnimationControls {
  const section = document.createElement("section");
  section.className = "modal-animation-controls";
  section.innerHTML = "<h2>Animation</h2>";

  const playback = document.createElement("div");
  playback.className = "view-buttons";
  const playButton = button("Play", callbacks.onPlay);
  const pauseButton = button("Pause", callbacks.onPause);
  const stopButton = button("Stop / Reset", callbacks.onStop);
  playback.append(playButton, pauseButton, stopButton);

  const loopLabel = document.createElement("label");
  loopLabel.className = "toggle";
  const loopInput = document.createElement("input");
  loopInput.type = "checkbox";
  loopInput.checked = true;
  loopInput.addEventListener("change", () => callbacks.onLoop(loopInput.checked));
  loopLabel.append(loopInput, document.createTextNode("Loop"));

  const speedButtons = document.createElement("div");
  speedButtons.className = "view-buttons";
  const speedButtonByValue = new Map<AnimationSpeed, HTMLButtonElement>();
  ([0.25, 0.5, 1, 1.5, 2] as AnimationSpeed[]).forEach((speed) => {
    const speedButton = button(`${speed}x`, () => callbacks.onSpeed(speed));
    speedButton.title = `${displayPeriodSeconds(speed).toFixed(2)} s display cycle`;
    speedButtonByValue.set(speed, speedButton);
    speedButtons.append(speedButton);
  });

  const note = document.createElement("p");
  note.className = "modal-animation-note";
  note.textContent =
    "动画速度仅用于可视化，不代表真实时间尺度；显示幅值不代表实际动力位移。";

  const setPlaying = (playing: boolean) => {
    playButton.classList.toggle("active", playing);
    pauseButton.classList.toggle("active", !playing);
  };
  const setSpeed = (speed: AnimationSpeed) => {
    speedButtonByValue.forEach((element, value) => element.classList.toggle("active", value === speed));
  };
  const setLoop = (loop: boolean) => {
    loopInput.checked = loop;
  };

  section.append(playback, loopLabel, speedButtons, note);
  setPlaying(false);
  setSpeed(1);
  setLoop(true);

  return { element: section, setPlaying, setSpeed, setLoop };
}
