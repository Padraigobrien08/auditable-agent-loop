"use client";

import { useEffect, useState } from "react";

const STEP_MS = 450;

/** Shows a saved list one item at a time, at an even pace. Until `play` is called, all of it is shown. */
export function useReplay<T>(all: T[]) {
  const [shown, setShown] = useState<number | null>(null);
  const playing = shown !== null && shown < all.length;

  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => setShown((n) => (n === null ? null : n + 1)), STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, shown]);

  return { items: shown === null ? all : all.slice(0, shown), playing, play: () => setShown(0), skip: () => setShown(null) };
}
