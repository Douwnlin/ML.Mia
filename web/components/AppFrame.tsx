"use client";

import { ReactNode, useEffect, useState } from "react";
import GesturePage from "@/components/GesturePage";
import { PageSwipeNavigationProvider } from "@/components/PageSwipeNavigationContext";
import { PageSwipeLockProvider } from "@/components/PageSwipeLockContext";
import MobileNav from "@/components/MobileNav";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";

export default function AppFrame({ children }: { children: ReactNode }) {
  const [isMobile, setIsMobile] = useState(false);

  useEffect(() => {
    const sync = () => setIsMobile(window.innerWidth < 768);
    sync();
    window.addEventListener("resize", sync);
    return () => window.removeEventListener("resize", sync);
  }, []);

  return (
    <PageSwipeLockProvider>
      <PageSwipeNavigationProvider>
        <div className="flex h-screen bg-[#0B0F1A] text-white">
          {isMobile ? null : <Sidebar />}
          <main
            className={`mia-main-scroll flex min-h-0 flex-1 flex-col overflow-y-auto overflow-x-hidden p-4 ${isMobile ? "pb-24" : "pb-4"}`}
          >
            <GesturePage>
              <PageTransition>{children}</PageTransition>
            </GesturePage>
          </main>
          {isMobile ? <MobileNav /> : null}
        </div>
      </PageSwipeNavigationProvider>
    </PageSwipeLockProvider>
  );
}
