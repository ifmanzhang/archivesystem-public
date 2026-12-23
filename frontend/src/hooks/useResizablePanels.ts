import { useState } from "react";

const LEFT_RAIL_WIDTH_KEY = "archivesystem.leftRailWidth";
const RIGHT_RAIL_WIDTH_KEY = "archivesystem.rightRailWidth";
const FILMSTRIP_HEIGHT_KEY = "archivesystem.filmstripHeight";
const LEFT_RAIL_MIN_WIDTH = 220;
const LEFT_RAIL_MAX_WIDTH = 560;
const RIGHT_RAIL_MIN_WIDTH = 260;
const RIGHT_RAIL_MAX_WIDTH = 560;
const FILMSTRIP_MIN_HEIGHT = 86;
const FILMSTRIP_MAX_HEIGHT = 260;

function readStoredNumber(key: string, fallback: number) {
  const raw = window.localStorage.getItem(key);
  const parsed = raw ? Number(raw) : Number.NaN;
  return Number.isFinite(parsed) ? parsed : fallback;
}

function clampNumber(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

export function useResizablePanels() {
  const [leftRailWidth, setLeftRailWidth] = useState(() =>
    clampNumber(readStoredNumber(LEFT_RAIL_WIDTH_KEY, 300), LEFT_RAIL_MIN_WIDTH, LEFT_RAIL_MAX_WIDTH),
  );
  const [rightRailWidth, setRightRailWidth] = useState(() =>
    clampNumber(readStoredNumber(RIGHT_RAIL_WIDTH_KEY, 330), RIGHT_RAIL_MIN_WIDTH, RIGHT_RAIL_MAX_WIDTH),
  );
  const [filmstripHeight, setFilmstripHeight] = useState(() =>
    clampNumber(readStoredNumber(FILMSTRIP_HEIGHT_KEY, 90), FILMSTRIP_MIN_HEIGHT, FILMSTRIP_MAX_HEIGHT),
  );

  function startRailResize(side: "left" | "right", event: React.MouseEvent<HTMLButtonElement>) {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = side === "left" ? leftRailWidth : rightRailWidth;
    let nextWidth = startWidth;

    function handleMove(moveEvent: MouseEvent) {
      const delta = moveEvent.clientX - startX;
      nextWidth = side === "left"
        ? clampNumber(startWidth + delta, LEFT_RAIL_MIN_WIDTH, LEFT_RAIL_MAX_WIDTH)
        : clampNumber(startWidth - delta, RIGHT_RAIL_MIN_WIDTH, RIGHT_RAIL_MAX_WIDTH);
      if (side === "left") {
        setLeftRailWidth(nextWidth);
      } else {
        setRightRailWidth(nextWidth);
      }
    }

    function handleUp() {
      window.removeEventListener("mousemove", handleMove);
      window.removeEventListener("mouseup", handleUp);
      window.localStorage.setItem(side === "left" ? LEFT_RAIL_WIDTH_KEY : RIGHT_RAIL_WIDTH_KEY, String(Math.round(nextWidth)));
      document.body.classList.remove("rail-resizing");
    }

    document.body.classList.add("rail-resizing");
    window.addEventListener("mousemove", handleMove);
    window.addEventListener("mouseup", handleUp);
  }

  function startFilmstripResize(event: React.MouseEvent<HTMLButtonElement>) {
    event.preventDefault();
    const startY = event.clientY;
    const startHeight = filmstripHeight;
    let nextHeight = startHeight;

    function handleMove(moveEvent: MouseEvent) {
      const delta = moveEvent.clientY - startY;
      nextHeight = clampNumber(startHeight - delta, FILMSTRIP_MIN_HEIGHT, FILMSTRIP_MAX_HEIGHT);
      setFilmstripHeight(nextHeight);
    }

    function handleUp() {
      window.removeEventListener("mousemove", handleMove);
      window.removeEventListener("mouseup", handleUp);
      window.localStorage.setItem(FILMSTRIP_HEIGHT_KEY, String(Math.round(nextHeight)));
      document.body.classList.remove("filmstrip-resizing");
    }

    document.body.classList.add("filmstrip-resizing");
    window.addEventListener("mousemove", handleMove);
    window.addEventListener("mouseup", handleUp);
  }

  return {
    leftRailWidth,
    rightRailWidth,
    filmstripHeight,
    startRailResize,
    startFilmstripResize,
  };
}
