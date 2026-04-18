"use client";

type Props = {
  show: boolean;
  width: number;
  cols: number;
  rowHeight: number;
  margin: [number, number];
  containerPadding: [number, number];
};

/** Faint background grid aligned to react-grid-layout cells (edit mode only). */
export default function GridOverlay({ show, width, cols, rowHeight, margin, containerPadding }: Props) {
  if (!show) {
    return null;
  }
  const [mx, my] = margin;
  const [px, py] = containerPadding;
  const colWidth = (width - px * 2 - mx * Math.max(0, cols - 1)) / Math.max(1, cols);
  const stepX = colWidth + mx;
  const stepY = rowHeight + my;

  return (
    <div className="pointer-events-none absolute inset-0 z-0 rounded-xl">
      <div
        className="h-full w-full rounded-xl"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(255,255,255,0.07) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.07) 1px, transparent 1px)",
          backgroundSize: `${stepX}px ${stepY}px`,
          backgroundPosition: `${px}px ${py}px`,
        }}
      />
    </div>
  );
}
