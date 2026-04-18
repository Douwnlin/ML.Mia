"use client";

import { ReactNode, useEffect, useState } from "react";
import GridLayout from "react-grid-layout/legacy";

import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";

type DashboardGridProps = {
  storageKey: string;
  defaultLayout: Array<{ i: string; x: number; y: number; w: number; h: number }>;
  children: ReactNode;
};

export default function DashboardGrid({ storageKey, defaultLayout, children }: DashboardGridProps) {
  const [layout, setLayout] = useState<Array<{ i: string; x: number; y: number; w: number; h: number }>>(defaultLayout);
  const [editMode, setEditMode] = useState(false);
  const [width, setWidth] = useState(1200);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(storageKey);
      if (!raw) {
        return;
      }
      const parsed = JSON.parse(raw) as Array<{ i: string; x: number; y: number; w: number; h: number }>;
      if (Array.isArray(parsed)) {
        setLayout(parsed);
      }
    } catch {
      // Ignore malformed saved layouts.
    }
  }, [storageKey]);

  useEffect(() => {
    const update = () => setWidth(Math.max(900, window.innerWidth - 150));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);

  const onLayoutChange = (nextLayout: readonly { i: string; x: number; y: number; w: number; h: number }[]) => {
    const normalized = nextLayout.map((item) => ({
      i: item.i,
      x: item.x,
      y: item.y,
      w: item.w,
      h: item.h,
    }));
    setLayout(normalized);
    try {
      localStorage.setItem(storageKey, JSON.stringify(normalized));
    } catch {
      // Ignore localStorage failures.
    }
  };

  return (
    <div onContextMenu={(e) => e.preventDefault()}>
      <div className="mb-3 flex justify-end">
        <button
          onClick={() => setEditMode((prev) => !prev)}
          className={`rounded px-3 py-1 text-sm ${editMode ? "bg-blue-600" : "bg-gray-700"}`}
        >
          {editMode ? "Edit Layout: ON" : "Edit Layout: OFF"}
        </button>
      </div>
      <GridLayout
        className="layout"
        layout={layout}
        onLayoutChange={onLayoutChange}
        cols={12}
        width={width}
        rowHeight={42}
        margin={[12, 12]}
        draggableHandle=".drag-handle"
        compactType="vertical"
        isDraggable={editMode}
        isResizable={editMode}
      >
        {children}
      </GridLayout>
    </div>
  );
}
