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

export default function Sidebar() {
  const pathname = usePathname();
  const { surfaceProps, panEnabled } = usePageSwipeNavigation();

  const isActive = (href: Route) => {
    if (href === "/") {
      return pathname === "/";
    }
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  return (
    <aside
      {...(panEnabled ? surfaceProps : {})}
      className={`flex h-screen w-20 flex-col items-center bg-[#0B0F1A] py-6 ${panEnabled ? "cursor-grab active:cursor-grabbing" : ""}`}
    >
      <div className="mb-10 text-xl font-bold text-white">M</div>

      <nav className="flex flex-1 flex-col items-center justify-center gap-6">
        {ITEMS.map((item) => {
          const active = isActive(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              prefetch
              data-mia-nav-route
              aria-label={item.label}
              className={`relative flex h-12 w-12 items-center justify-center rounded-2xl text-xl transition-all duration-200 ease-in-out active:scale-95 ${
                active
                  ? "scale-110 bg-[#121826] text-white shadow-lg shadow-blue-500/10"
                  : "text-gray-500 hover:bg-[#121826]/50 hover:text-gray-300"
              }`}
            >
              {active ? <div className="absolute inset-0 rounded-2xl bg-blue-500/5 blur-md" /> : null}
              <span className="relative z-10">{item.icon}</span>
            </Link>
          );
        })}
      </nav>
    </aside>
  );
}
