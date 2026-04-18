"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

type PageSwipeLockValue = {
  pageSwipeBlocked: boolean;
  /** Dashboard edit mode: blocks horizontal page swipe (grid drag/resize). */
  setEditModeSwipeLock: (locked: boolean) => void;
  /** Call when user touches the chart; ref-counted for multiple charts / pointers. */
  acquireChartSwipeLock: () => void;
  releaseChartSwipeLock: () => void;
};

const PageSwipeLockContext = createContext<PageSwipeLockValue | null>(null);

export function PageSwipeLockProvider({ children }: { children: ReactNode }) {
  const [editLock, setEditLock] = useState(false);
  const [chartLockCount, setChartLockCount] = useState(0);
  const pageSwipeBlocked = editLock || chartLockCount > 0;

  const setEditModeSwipeLock = useCallback((locked: boolean) => {
    setEditLock(locked);
  }, []);

  const acquireChartSwipeLock = useCallback(() => {
    setChartLockCount((n) => n + 1);
  }, []);

  const releaseChartSwipeLock = useCallback(() => {
    setChartLockCount((n) => Math.max(0, n - 1));
  }, []);

  const value = useMemo(
    () => ({
      pageSwipeBlocked,
      setEditModeSwipeLock,
      acquireChartSwipeLock,
      releaseChartSwipeLock,
    }),
    [pageSwipeBlocked, setEditModeSwipeLock, acquireChartSwipeLock, releaseChartSwipeLock],
  );

  return <PageSwipeLockContext.Provider value={value}>{children}</PageSwipeLockContext.Provider>;
}

/** When true, horizontal page swipe (GesturePage) is disabled so nested drags / chart pan work. */
export function usePageSwipeLock(): PageSwipeLockValue {
  const ctx = useContext(PageSwipeLockContext);
  if (!ctx) {
    return {
      pageSwipeBlocked: false,
      setEditModeSwipeLock: () => {},
      acquireChartSwipeLock: () => {},
      releaseChartSwipeLock: () => {},
    };
  }
  return ctx;
}
