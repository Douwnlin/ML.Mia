"use client";

import { AnimatePresence, motion } from "framer-motion";
import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { usePathname } from "next/navigation";

import { resolveRouteIndex } from "@/components/navigationRoutes";
import { usePageSwipeLock } from "@/components/PageSwipeLockContext";

export default function PageTransition({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { pageSwipeBlocked } = usePageSwipeLock();
  const currentIndex = useMemo(() => resolveRouteIndex(pathname), [pathname]);
  const previousIndexRef = useRef(currentIndex);
  const [direction, setDirection] = useState(1);
  const [duration, setDuration] = useState(0.08);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const speed = params.get("speed");
    setDuration(speed === "fast" ? 0.05 : 0.08);
  }, [pathname]);

  useEffect(() => {
    if (currentIndex < 0) {
      return;
    }
    const previousIndex = previousIndexRef.current;
    if (previousIndex === currentIndex) {
      return;
    }
    setDirection(currentIndex > previousIndex ? 1 : -1);
    previousIndexRef.current = currentIndex;
  }, [currentIndex]);

  // Stable tree: do not swap to a different wrapper when editing — that remounted pages and reset data.
  // When blocked: skip enter/exit motion so content stays in normal flow for the dashboard grid.
  const t = pageSwipeBlocked ? 0 : duration;
  const instant = { duration: 0, ease: "easeInOut" as const };
  const bgExit = pageSwipeBlocked ? { x: 0 } : { x: direction * -30 };
  const fgExit = pageSwipeBlocked
    ? { x: 0, opacity: 1, scale: 1, filter: "blur(0px)" }
    : { x: direction * -100, opacity: 0, scale: 0.98, filter: "blur(6px)" };
  return (
    <AnimatePresence mode="wait" initial={false}>
      <div
        key={pathname}
        className={`relative flex min-h-full w-full min-w-0 flex-1 flex-col overflow-x-hidden bg-[#0B0F1A] ${
          pageSwipeBlocked ? "" : "pointer-events-none"
        }`}
      >
        <motion.div
          className="pointer-events-none absolute inset-0 bg-[#0B0F1A]"
          initial={pageSwipeBlocked ? { x: 0 } : { x: direction * 30 }}
          animate={{ x: 0 }}
          exit={bgExit}
          transition={pageSwipeBlocked ? instant : { duration: t, ease: "easeInOut" }}
        />
        <motion.div
          initial={
            pageSwipeBlocked
              ? { x: 0, opacity: 1, scale: 1, filter: "blur(0px)" }
              : { x: direction * 24, opacity: 1, scale: 1, filter: "blur(0px)" }
          }
          animate={{ x: 0, opacity: 1, scale: 1, filter: "blur(0px)" }}
          exit={fgExit}
          transition={pageSwipeBlocked ? instant : { duration: t, ease: "easeInOut" }}
          className={`relative z-10 flex min-h-full w-full min-w-0 flex-1 flex-col ${
            pageSwipeBlocked ? "" : "pointer-events-none will-change-transform"
          }`}
          style={
            pageSwipeBlocked
              ? { transform: "none", filter: "none", willChange: "auto", backfaceVisibility: "visible" }
              : { backfaceVisibility: "hidden" }
          }
        >
          {children}
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
