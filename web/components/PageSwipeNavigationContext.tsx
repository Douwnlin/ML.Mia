"use client";

import { useMotionValue, useSpring, useTransform } from "framer-motion";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  type HTMLAttributes,
  type ReactNode,
} from "react";
import type { Route } from "next";
import { usePathname, useRouter } from "next/navigation";

import { NAVIGATION_ROUTES, resolveRouteIndex } from "@/components/navigationRoutes";
import { usePageSwipeLock } from "@/components/PageSwipeLockContext";

const USE_RUBBER_BAND = false;

const SPRING = { stiffness: 300, damping: 30 };
const RESISTANCE_DIVISOR = 300;
const EDGE_PULL_DAMPING = 0.3;
const THROW_VELOCITY = 400;
const THROW_OFFSET = 80;
const SWIPE_SLOP_PX = 12;
const WHEEL_NAV_DEBOUNCE_MS = 450;
const WHEEL_DELTA_THRESHOLD = 28;
/** Reserve right/bottom edges for native scrollbars so swipe capture does not steal drags. */
const SCROLLBAR_GUTTER_MIN_PX = 16;

function clientPointInScrollbarGutter(clientX: number, clientY: number): boolean {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return false;
  }
  const el = document.documentElement;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const vGutter = Math.max(SCROLLBAR_GUTTER_MIN_PX, vw - el.clientWidth);
  const hGutter = Math.max(SCROLLBAR_GUTTER_MIN_PX, vh - el.clientHeight);
  if (clientX > vw - vGutter) {
    return true;
  }
  if (clientY > vh - hGutter) {
    return true;
  }
  return false;
}

type SwipePhase = "idle" | "pending" | "swiping";

export type PageSwipeNavigationSurfaceProps = Pick<
  HTMLAttributes<HTMLDivElement>,
  | "onPointerDownCapture"
  | "onPointerMoveCapture"
  | "onPointerUpCapture"
  | "onPointerCancelCapture"
  | "onLostPointerCapture"
>;

type Ctx = {
  /** Attach to main column, sidebar chrome, mobile nav bar (not route buttons). */
  surfaceProps: PageSwipeNavigationSurfaceProps;
  panEnabled: boolean;
  pageSwipeBlocked: boolean;
  /** For GesturePage motion + parallax */
  springX: ReturnType<typeof useSpring>;
  parallaxX: ReturnType<typeof useTransform<number, number>>;
};

const PageSwipeNavigationContext = createContext<Ctx | null>(null);

export function usePageSwipeNavigation(): Ctx {
  const ctx = useContext(PageSwipeNavigationContext);
  if (!ctx) {
    throw new Error("usePageSwipeNavigation must be used within PageSwipeNavigationProvider");
  }
  return ctx;
}

const EMPTY_SURFACE_PROPS = {} as PageSwipeNavigationSurfaceProps;

export function PageSwipeNavigationProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { pageSwipeBlocked } = usePageSwipeLock();
  const x = useMotionValue(0);
  const springX = useSpring(x, SPRING);
  const parallaxX = useTransform(springX, (v) => v * 0.3);

  const swipePhaseRef = useRef<SwipePhase>("idle");
  const captureElRef = useRef<HTMLElement | null>(null);
  const lastWheelNavAt = useRef(0);
  const wheelAccX = useRef(0);

  const panSession = useRef<{
    originX: number;
    originY: number;
    lastX: number;
    lastT: number;
    vx: number;
    pointerId: number;
  } | null>(null);

  useEffect(() => {
    if (pageSwipeBlocked) {
      x.set(0);
      panSession.current = null;
      swipePhaseRef.current = "idle";
      captureElRef.current = null;
    }
  }, [pageSwipeBlocked, x]);

  const currentIndex = resolveRouteIndex(pathname);
  const atStart = currentIndex === 0;
  const atEnd = currentIndex === NAVIGATION_ROUTES.length - 1;

  const pushWithSpeed = useCallback(
    (nextPath: string, fast: boolean) => {
      const params = new URLSearchParams();
      params.set("speed", fast ? "fast" : "normal");
      router.push(`${nextPath}?${params.toString()}` as Route);
    },
    [router],
  );

  const navigateFromWheel = useCallback(
    (deltaX: number) => {
      if (pageSwipeBlocked || currentIndex < 0) {
        return;
      }
      const now = performance.now();
      if (now - lastWheelNavAt.current < WHEEL_NAV_DEBOUNCE_MS) {
        return;
      }
      lastWheelNavAt.current = now;
      const fast = Math.abs(deltaX) > 80;
      if (deltaX < 0 && currentIndex < NAVIGATION_ROUTES.length - 1) {
        pushWithSpeed(NAVIGATION_ROUTES[currentIndex + 1], fast);
      } else if (deltaX > 0 && currentIndex > 0) {
        pushWithSpeed(NAVIGATION_ROUTES[currentIndex - 1], fast);
      }
    },
    [currentIndex, pageSwipeBlocked, pushWithSpeed],
  );

  useLayoutEffect(() => {
    if (pageSwipeBlocked) {
      return;
    }
    const onWheel = (e: WheelEvent) => {
      const t = e.target;
      if (t instanceof Element && t.closest("[data-mia-no-page-swipe]")) {
        return;
      }
      // Do not hijack wheel when the target is inside a scrollable region (nested panels / tables).
      if (t instanceof Element) {
        let el: Element | null = t;
        while (el && el !== document.documentElement) {
          const he = el as HTMLElement;
          const st = window.getComputedStyle(he);
          const oy = st.overflowY;
          const ox = st.overflowX;
          const canScrollY =
            (oy === "auto" || oy === "scroll" || oy === "overlay") &&
            he.scrollHeight > he.clientHeight + 1;
          const canScrollX =
            (ox === "auto" || ox === "scroll" || ox === "overlay") &&
            he.scrollWidth > he.clientWidth + 1;
          if (canScrollY && Math.abs(e.deltaY) >= Math.abs(e.deltaX)) {
            return;
          }
          if (canScrollX && Math.abs(e.deltaX) >= Math.abs(e.deltaY)) {
            return;
          }
          el = el.parentElement;
        }
      }
      const ax = Math.abs(e.deltaX);
      const ay = Math.abs(e.deltaY);
      if (ax < WHEEL_DELTA_THRESHOLD && ax <= ay * 1.2) {
        return;
      }
      e.preventDefault();
      wheelAccX.current += e.deltaX;
      const acc = wheelAccX.current;
      if (Math.abs(acc) < 60) {
        return;
      }
      wheelAccX.current = 0;
      navigateFromWheel(acc);
    };
    window.addEventListener("wheel", onWheel, { capture: true, passive: false });
    return () => window.removeEventListener("wheel", onWheel, { capture: true });
  }, [pageSwipeBlocked, navigateFromWheel, pathname]);

  const applyDisplacement = useCallback(
    (raw: number) => {
      let r = raw;
      if ((atStart && r > 0) || (atEnd && r < 0)) {
        r *= EDGE_PULL_DAMPING;
      }
      if (USE_RUBBER_BAND) {
        return Math.sign(r) * Math.log(1 + Math.abs(r)) * 40;
      }
      return r / (1 + Math.abs(r) / RESISTANCE_DIVISOR);
    },
    [atEnd, atStart],
  );

  const endSwipeFromOffset = useCallback(
    (offsetX: number, vxPxPerS: number) => {
      const fast = Math.abs(vxPxPerS) > 350;
      if (currentIndex >= 0) {
        if ((vxPxPerS < -THROW_VELOCITY || offsetX < -THROW_OFFSET) && currentIndex < NAVIGATION_ROUTES.length - 1) {
          pushWithSpeed(NAVIGATION_ROUTES[currentIndex + 1], fast);
        } else if ((vxPxPerS > THROW_VELOCITY || offsetX > THROW_OFFSET) && currentIndex > 0) {
          pushWithSpeed(NAVIGATION_ROUTES[currentIndex - 1], fast);
        }
      }
      x.set(0);
      panSession.current = null;
      swipePhaseRef.current = "idle";
      captureElRef.current = null;
    },
    [currentIndex, pushWithSpeed, x],
  );

  const clearSwipe = useCallback(() => {
    x.set(0);
    panSession.current = null;
    swipePhaseRef.current = "idle";
    captureElRef.current = null;
  }, [x]);

  const shouldIgnoreSwipeTarget = useCallback((target: EventTarget | null): boolean => {
    if (!(target instanceof Element)) {
      return true;
    }
    if (target.closest("[data-mia-no-page-swipe]")) {
      return true;
    }
    if (target.closest("[data-mia-nav-route]")) {
      return true;
    }
    if (target.closest("input, textarea, select, option, [contenteditable='true']")) {
      return true;
    }
    return false;
  }, []);

  const onPointerDownCapture = useCallback(
    (e: React.PointerEvent) => {
      if (pageSwipeBlocked || !e.isPrimary) {
        return;
      }
      if (e.pointerType === "mouse" && e.button !== 0) {
        return;
      }
      if (clientPointInScrollbarGutter(e.clientX, e.clientY)) {
        return;
      }
      if (shouldIgnoreSwipeTarget(e.target)) {
        return;
      }
      const now = performance.now();
      swipePhaseRef.current = "pending";
      panSession.current = {
        originX: e.clientX,
        originY: e.clientY,
        lastX: e.clientX,
        lastT: now,
        vx: 0,
        pointerId: e.pointerId,
      };
    },
    [pageSwipeBlocked, shouldIgnoreSwipeTarget],
  );

  const onPointerMoveCapture = useCallback(
    (e: React.PointerEvent) => {
      if (pageSwipeBlocked) {
        return;
      }
      const s = panSession.current;
      if (!s || s.pointerId !== e.pointerId) {
        return;
      }
      const phase = swipePhaseRef.current;
      if (phase === "idle") {
        return;
      }

      const dx = e.clientX - s.originX;
      const dy = e.clientY - s.originY;

      if (phase === "pending") {
        if (Math.hypot(dx, dy) < SWIPE_SLOP_PX) {
          return;
        }
        if (Math.abs(dy) >= Math.abs(dx)) {
          clearSwipe();
          return;
        }
        swipePhaseRef.current = "swiping";
        e.preventDefault();
        const el = e.currentTarget as HTMLElement;
        captureElRef.current = el;
        try {
          el.setPointerCapture(e.pointerId);
        } catch {
          /* ignore */
        }
      }

      if (swipePhaseRef.current !== "swiping") {
        return;
      }
      e.preventDefault();
      const now = performance.now();
      const dt = Math.max(0.001, (now - s.lastT) / 1000);
      const instVx = (e.clientX - s.lastX) / dt;
      s.vx = s.vx * 0.6 + instVx * 0.4;
      s.lastX = e.clientX;
      s.lastT = now;
      x.set(applyDisplacement(dx));
    },
    [applyDisplacement, clearSwipe, pageSwipeBlocked, x],
  );

  const onPointerUpLike = useCallback(
    (e: React.PointerEvent) => {
      const s = panSession.current;
      if (!s || s.pointerId !== e.pointerId) {
        return;
      }
      const cap = captureElRef.current;
      try {
        cap?.releasePointerCapture(e.pointerId);
      } catch {
        /* ignore */
      }
      captureElRef.current = null;

      if (swipePhaseRef.current === "pending") {
        clearSwipe();
        return;
      }
      if (swipePhaseRef.current === "swiping") {
        const offsetX = e.clientX - s.originX;
        const vxPxPerS = s.vx;
        endSwipeFromOffset(offsetX, vxPxPerS);
      }
    },
    [clearSwipe, endSwipeFromOffset],
  );

  const onLostPointerCapture = useCallback(() => {
    clearSwipe();
  }, [clearSwipe]);

  const panEnabled = !pageSwipeBlocked;

  const surfaceProps: PageSwipeNavigationSurfaceProps = useMemo(
    () =>
      panEnabled
        ? {
            onPointerDownCapture,
            onPointerMoveCapture,
            onPointerUpCapture: onPointerUpLike,
            onPointerCancelCapture: onPointerUpLike,
            onLostPointerCapture,
          }
        : EMPTY_SURFACE_PROPS,
    [onLostPointerCapture, onPointerDownCapture, onPointerMoveCapture, onPointerUpLike, panEnabled],
  );

  const value = useMemo<Ctx>(
    () => ({
      surfaceProps,
      panEnabled,
      pageSwipeBlocked,
      springX,
      parallaxX,
    }),
    [pageSwipeBlocked, panEnabled, parallaxX, springX, surfaceProps],
  );

  return <PageSwipeNavigationContext.Provider value={value}>{children}</PageSwipeNavigationContext.Provider>;
}
