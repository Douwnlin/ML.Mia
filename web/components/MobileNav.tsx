"use client";

import type { Route } from "next";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { usePageSwipeNavigation } from "@/components/PageSwipeNavigationContext";

const ITEMS = [
  { href: "/", icon: "📈", label: "Home" },
  { href: "/simulation", icon: "✏️", label: "Sim" },
  { href: "/strategy", icon: "🧠", label: "Strategy" },
  { href: "/settings", icon: "⚙️", label: "Settings" },
] as const satisfies ReadonlyArray<{ href: Route; icon: string; label: string }>;

export default function MobileNav() {
  const pathname = usePathname();
  const { surfaceProps, panEnabled } = usePageSwipeNavigation();

  const isActive = (href: Route) => {
    if (href === "/") {
      return pathname === "/";
    }
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  return (
    <nav
      {...(panEnabled ? surfaceProps : {})}
      className={`fixed bottom-0 left-0 z-50 flex h-16 w-full items-center justify-around border-t border-gray-800 bg-[#0B0F1A]/90 backdrop-blur md:hidden ${panEnabled ? "cursor-grab active:cursor-grabbing" : ""}`}
    >
      {ITEMS.map((item) => {
        const active = isActive(item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            prefetch
            data-mia-nav-route
            aria-label={item.label}
            className="flex flex-col items-center justify-center active:scale-95"
          >
            <div
              className={`flex h-10 w-10 items-center justify-center rounded-xl text-lg transition-all ${
                active ? "bg-[#121826] text-white shadow-md shadow-blue-500/10" : "text-gray-500"
              }`}
            >
              <span>{item.icon}</span>
            </div>
          </Link>
        );
      })}
    </nav>
  );
}
