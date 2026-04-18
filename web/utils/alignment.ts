type LayoutItem = { i: string; x: number; y: number; w: number; h: number };

export type AlignmentGuide = {
  type: "vertical" | "horizontal";
  value: number; // grid-space coordinate
} | {
  type: "spacing";
  axis: "x" | "y";
  start: number;
  end: number;
  anchor: number;
};

type SnapResult = {
  x: number;
  y: number;
  guideLines: AlignmentGuide[];
};

const roundToGrid = (value: number) => Math.max(0, Math.round(value * 1000) / 1000);
const isSpacingGuide = (guide: AlignmentGuide): guide is Extract<AlignmentGuide, { type: "spacing" }> => guide.type === "spacing";

export function getSnapPosition(layout: LayoutItem[], current: LayoutItem, threshold = 0.8): SnapResult {
  let snapX = Number(current.x) || 0;
  let snapY = Number(current.y) || 0;
  const guideLines: AlignmentGuide[] = [];

  const currentLeft = snapX;
  const currentRight = snapX + (Number(current.w) || 0);
  const currentTop = snapY;
  const currentBottom = snapY + (Number(current.h) || 0);
  const currentCenterX = snapX + (Number(current.w) || 0) / 2;
  const currentCenterY = snapY + (Number(current.h) || 0) / 2;

  for (const item of layout) {
    if (!item || item.i === current.i) {
      continue;
    }
    const itemLeft = Number(item.x) || 0;
    const itemRight = itemLeft + (Number(item.w) || 0);
    const itemTop = Number(item.y) || 0;
    const itemBottom = itemTop + (Number(item.h) || 0);
    const itemCenterX = itemLeft + (Number(item.w) || 0) / 2;
    const itemCenterY = itemTop + (Number(item.h) || 0) / 2;

    // Left / Right / Center X snapping
    if (Math.abs(itemLeft - currentLeft) < threshold) {
      snapX = itemLeft;
      guideLines.push({ type: "vertical", value: itemLeft });
    }
    if (Math.abs(itemRight - currentRight) < threshold) {
      snapX = itemRight - (Number(current.w) || 0);
      guideLines.push({ type: "vertical", value: itemRight });
    }
    if (Math.abs(itemCenterX - currentCenterX) < threshold) {
      snapX = itemCenterX - (Number(current.w) || 0) / 2;
      guideLines.push({ type: "vertical", value: itemCenterX });
    }

    // Top / Bottom / Center Y snapping
    if (Math.abs(itemTop - currentTop) < threshold) {
      snapY = itemTop;
      guideLines.push({ type: "horizontal", value: itemTop });
    }
    if (Math.abs(itemBottom - currentBottom) < threshold) {
      snapY = itemBottom - (Number(current.h) || 0);
      guideLines.push({ type: "horizontal", value: itemBottom });
    }
    if (Math.abs(itemCenterY - currentCenterY) < threshold) {
      snapY = itemCenterY - (Number(current.h) || 0) / 2;
      guideLines.push({ type: "horizontal", value: itemCenterY });
    }
  }

  // Snap to container edges.
  if (snapX < threshold) {
    snapX = 0;
    guideLines.push({ type: "vertical", value: 0 });
  }
  if (snapY < threshold) {
    snapY = 0;
    guideLines.push({ type: "horizontal", value: 0 });
  }

  // De-duplicate guides.
  const deduped = guideLines.filter((g, idx, arr) => {
    if (isSpacingGuide(g)) {
      return (
        arr.findIndex(
          (x) =>
            isSpacingGuide(x) &&
            x.axis === g.axis &&
            Math.abs(Number(x.start) - Number(g.start)) < 0.001 &&
            Math.abs(Number(x.end) - Number(g.end)) < 0.001,
        ) === idx
      );
    }
    return (
      arr.findIndex(
        (x) => !isSpacingGuide(x) && x.type === g.type && Math.abs(Number(x.value) - Number(g.value)) < 0.001,
      ) === idx
    );
  });

  return { x: roundToGrid(snapX), y: roundToGrid(snapY), guideLines: deduped };
}
