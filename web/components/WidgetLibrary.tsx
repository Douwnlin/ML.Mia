"use client";

import { WIDGETS, WidgetType } from "@/components/widgets";

export default function WidgetLibrary({
  onDragWidgetStart,
  onAddWidget,
}: {
  onDragWidgetStart: (type: WidgetType) => void;
  onAddWidget: (type: WidgetType) => void;
}) {
  const items = (Object.keys(WIDGETS) as WidgetType[]).sort((a, b) => {
    const rank = (k: WidgetType) => (k === "control" ? 0 : k === "remote" ? 1 : 2);
    const ra = rank(a);
    const rb = rank(b);
    if (ra !== rb) {
      return ra - rb;
    }
    return WIDGETS[a].name.localeCompare(WIDGETS[b].name);
  });

  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-3 font-semibold">Drag or Click To Add</h2>
      <div className="space-y-2" data-testid="widget-library-list">
        {items.map((w) => (
          <div
            key={w}
            draggable
            onDragStart={(e) => {
              onDragWidgetStart(w);
              e.dataTransfer.setData("text/plain", w);
              e.dataTransfer.setData("application/x-mia-widget", w);
              e.dataTransfer.effectAllowed = "copy";
            }}
            onClick={() => onAddWidget(w)}
            className="block w-full cursor-grab rounded p-2 text-left text-sm hover:bg-gray-700 active:cursor-grabbing"
          >
            {WIDGETS[w].name}
          </div>
        ))}
      </div>
    </div>
  );
}
