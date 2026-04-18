"use client";

import dynamic from "next/dynamic";
import type { WidgetContext, WidgetType } from "@/components/widgets";

const DashboardBuilder = dynamic(() => import("@/components/DashboardBuilder"), {
  ssr: false,
  loading: () => (
    <div className="pointer-events-none flex min-h-0 w-full min-w-0 flex-1 flex-col">
      <div className="flex min-h-[min(70vh,520px)] min-w-0 flex-1 flex-col rounded-xl border border-gray-800/80 bg-[#0B0F1A] p-4">
        <div className="mb-3 flex gap-2">
          <div className="h-10 w-10 animate-pulse rounded-xl bg-[#121826]" />
          <div className="h-10 w-10 animate-pulse rounded-xl bg-[#121826]" />
        </div>
        <div className="min-h-0 flex-1 animate-pulse rounded-xl bg-[#121826]/40" />
      </div>
    </div>
  ),
});

type Props = {
  storageKey: string;
  context: WidgetContext;
  initialWidgets: WidgetType[];
};

/** Code-splits the grid + widget registry so first paint is lighter. */
export default function DashboardBuilderGate(props: Props) {
  return <DashboardBuilder {...props} />;
}
