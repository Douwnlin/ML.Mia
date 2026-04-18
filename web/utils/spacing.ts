import type { AlignmentGuide } from "@/utils/alignment";

type LayoutItem = { i: string; x: number; y: number; w: number; h: number };

type SpacingSnapResult = {
  x: number;
  y: number;
  snappedX: boolean;
  snappedY: boolean;
  guides: AlignmentGuide[];
};

export function getSpacingSnap(layout: LayoutItem[], current: LayoutItem, threshold = 3): SpacingSnapResult {
  let snapX = Number(current.x) || 0;
  let snapY = Number(current.y) || 0;
  let snappedX = false;
  let snappedY = false;
  const guides: AlignmentGuide[] = [];

  for (const a of layout) {
    for (const b of layout) {
      if (!a || !b || a.i === b.i || a.i === current.i || b.i === current.i) {
        continue;
      }

      // Horizontal equal-gap detection: (a -> b) vs (a -> current)
      const gapABx = Number(b.x) - (Number(a.x) + Number(a.w));
      const gapCurrentX = Number(current.x) - (Number(a.x) + Number(a.w));
      if (Math.abs(gapABx - gapCurrentX) <= threshold) {
        snapX = Number(a.x) + Number(a.w) + gapABx;
        snappedX = true;
        guides.push({
          type: "spacing",
          axis: "x",
          start: Number(a.x) + Number(a.w),
          end: snapX,
          anchor: Number(current.y) + Number(current.h) / 2,
        });
      }

      // Vertical equal-gap detection: (a -> b) vs (a -> current)
      const gapABy = Number(b.y) - (Number(a.y) + Number(a.h));
      const gapCurrentY = Number(current.y) - (Number(a.y) + Number(a.h));
      if (Math.abs(gapABy - gapCurrentY) <= threshold) {
        snapY = Number(a.y) + Number(a.h) + gapABy;
        snappedY = true;
        guides.push({
          type: "spacing",
          axis: "y",
          start: Number(a.y) + Number(a.h),
          end: snapY,
          anchor: Number(current.x) + Number(current.w) / 2,
        });
      }
    }
  }

  return { x: snapX, y: snapY, snappedX, snappedY, guides };
}
