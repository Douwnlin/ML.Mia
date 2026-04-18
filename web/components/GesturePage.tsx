"use client";

import { motion } from "framer-motion";
import { type ReactNode } from "react";

import { usePageSwipeNavigation } from "@/components/PageSwipeNavigationContext";

export default function GesturePage({ children }: { children: ReactNode }) {
  const { surfaceProps, panEnabled, pageSwipeBlocked, springX, parallaxX } = usePageSwipeNavigation();

  return (
    <div
      {...surfaceProps}
      className={`relative flex min-h-full w-full min-w-0 flex-1 flex-col overflow-x-hidden bg-[#0B0F1A] ${
        pageSwipeBlocked ? "touch-auto" : "touch-pan-y"
      } ${panEnabled ? "cursor-grab active:cursor-grabbing" : ""}`}
    >
      {!pageSwipeBlocked ? (
        <motion.div
          className="pointer-events-none absolute inset-0 z-0 bg-[#0B0F1A]"
          style={{ x: parallaxX }}
          aria-hidden
        />
      ) : null}

      <motion.div
        style={pageSwipeBlocked ? { x: 0 } : { x: springX }}
        className={`relative z-10 flex min-h-full w-full min-w-0 flex-1 flex-col ${
          pageSwipeBlocked ? "" : "pointer-events-none"
        }`}
      >
        {children}
      </motion.div>
    </div>
  );
}
