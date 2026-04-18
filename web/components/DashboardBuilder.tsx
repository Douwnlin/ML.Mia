"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import GridLayout from "react-grid-layout/legacy";

import GridOverlay from "@/components/GridOverlay";
import InstallButton from "@/components/InstallButton";
import WidgetLibrary from "@/components/WidgetLibrary";
import { WIDGETS, WidgetContext, WidgetType } from "@/components/widgets";
import { usePageSwipeLock } from "@/components/PageSwipeLockContext";
import {
  activeLayoutStorageKey,
  clearAllMiaDashboardLayoutKeys,
  loadLegacySavedLayoutsRaw,
  MIA_DASHBOARD_SAVED_LAYOUTS_KEY,
  readActiveLayoutNameForPage,
  savedLayoutsCatalogKey,
} from "@/lib/miaDashboardStorage";

import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";

type WidgetInstance = { id: string; type: WidgetType };
type LayoutItem = { i: string; x: number; y: number; w: number; h: number; minW?: number; minH?: number };
type SavedLayoutProfile = { widgets: WidgetInstance[]; layout: LayoutItem[]; updatedAt: number; version?: number };
type SavedLayoutMap = Record<string, SavedLayoutProfile>;

const GRID_COLS = 48;
const GRID_ROW_HEIGHT = 18;
const GRID_MARGIN: [number, number] = [6, 6];
const GRID_PADDING: [number, number] = [6, 6];
const WIDTH_SCALE = 3;
const HEIGHT_SCALE = 2;
const LAYOUT_SCHEMA_VERSION = 4;

type Props = {
  storageKey: string;
  context: WidgetContext;
  initialWidgets: WidgetType[];
};

export default function DashboardBuilder({ storageKey, context, initialWidgets }: Props) {
  const DEFAULT_LAYOUT_NAME = "Default";
  const { setEditModeSwipeLock } = usePageSwipeLock();
  const [edit, setEdit] = useState(false);
  const [width, setWidth] = useState(1200);
  const [widgets, setWidgets] = useState<WidgetInstance[]>(() => []);
  const [layout, setLayout] = useState<LayoutItem[]>(() => []);
  const [showLibrary, setShowLibrary] = useState(false);
  const [dragWidgetType, setDragWidgetType] = useState<WidgetType | null>(null);
  const [isDragOverGrid, setIsDragOverGrid] = useState(false);
  const [saveStatus, setSaveStatus] = useState<"idle" | "saved">("idle");
  const [savedLayouts, setSavedLayouts] = useState<SavedLayoutMap>({});
  const [activeLayoutName, setActiveLayoutName] = useState<string>(DEFAULT_LAYOUT_NAME);
  const [isHydrated, setIsHydrated] = useState(false);
  const [editStoreReady, setEditStoreReady] = useState(false);
  const [showCustomizationMenu, setShowCustomizationMenu] = useState(false);
  const isApplyingLayoutRef = useRef(false);
  const customizationMenuRef = useRef<HTMLDivElement | null>(null);

  const minWidgetSize = (type: WidgetType) => ({
    w: Math.max(2, Number(WIDGETS[type].minW || 2) * WIDTH_SCALE),
    h: Math.max(2, Number(WIDGETS[type].minH || 2) * HEIGHT_SCALE),
  });

  const toDefaultLayout = (items: WidgetInstance[]) =>
    items.map((w, idx) => {
      const size = minWidgetSize(w.type);
      return {
        i: w.id,
        x: (idx % 3) * 16,
        y: Math.floor(idx / 3) * 10,
        w: size.w,
        h: size.h,
        minW: minWidgetSize(w.type).w,
        minH: minWidgetSize(w.type).h,
      };
    });

  const normalizeLayout = (rawLayout: LayoutItem[], widgetsById: Map<string, WidgetType>, legacyScale: boolean) =>
    (rawLayout || [])
      .filter((item) => widgetsById.has(item.i))
      .map((item) => {
        const widgetType = (widgetsById.get(item.i) || "chart") as WidgetType;
        const minSize = minWidgetSize(widgetType);
        const baseX = Math.max(0, Number(item.x) || 0);
        const baseY = Math.max(0, Number(item.y) || 0);
        const baseW = Math.max(minSize.w, Number(item.w) || minSize.w);
        const baseH = Math.max(minSize.h, Number(item.h) || minSize.h);
        return {
          i: item.i,
          x: legacyScale ? baseX * WIDTH_SCALE : baseX,
          y: legacyScale ? baseY * HEIGHT_SCALE : baseY,
          w: legacyScale ? Math.max(minSize.w, baseW * WIDTH_SCALE) : baseW,
          h: legacyScale ? Math.max(minSize.h, baseH * HEIGHT_SCALE) : baseH,
          minW: minSize.w,
          minH: minSize.h,
        };
      });

  const widgetStoreKey = `${storageKey}-widgets`;
  const layoutStoreKey = `${storageKey}-layout`;
  const editModeStoreKey = `${storageKey}-edit-mode`;
  const pageActiveLayoutKey = activeLayoutStorageKey(storageKey);
  const catalogStoreKey = useMemo(() => savedLayoutsCatalogKey(storageKey), [storageKey]);

  const initialWidgetsRef = useRef(initialWidgets);
  initialWidgetsRef.current = initialWidgets;

  useEffect(() => {
    const update = () => setWidth(Math.max(900, window.innerWidth - 220));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);

  // Hydrate dashboard from localStorage once per storageKey / catalog key.
  useLayoutEffect(() => {
    const sanitize = (rawWidgets: WidgetInstance[], rawLayout: LayoutItem[], fallbackWidgets: WidgetInstance[], version?: number) => {
      const safeWidgets = (rawWidgets || []).filter((w) => Boolean(w?.id) && Boolean(w?.type) && w.type in WIDGETS);
      const baseWidgets = safeWidgets.length ? safeWidgets : fallbackWidgets;
      const widgetsById = new Map(baseWidgets.map((w) => [w.id, w.type] as const));
      const maxW = Math.max(0, ...(rawLayout || []).map((item) => Number(item?.w) || 0));
      const isLegacyScale = version !== LAYOUT_SCHEMA_VERSION && maxW > 0 && maxW <= 12;
      let safeLayout = normalizeLayout(rawLayout, widgetsById, isLegacyScale);
      if (safeLayout.length && (version === undefined || version < 4)) {
        safeLayout = safeLayout.map((item) => {
          const widgetType = (widgetsById.get(item.i) || "chart") as WidgetType;
          const minSize = minWidgetSize(widgetType);
          return {
            ...item,
            w: minSize.w,
            h: minSize.h,
            minW: minSize.w,
            minH: minSize.h,
          };
        });
      }
      return {
        widgets: baseWidgets,
        layout: safeLayout.length ? safeLayout : toDefaultLayout(baseWidgets),
      };
    };

    try {
      const defaultWidgets = initialWidgetsRef.current
        .filter((t) => t in WIDGETS)
        .map((type, idx) => ({
          id: `${type}-seed-${idx}`,
          type,
        }));
      let savedMapRaw = localStorage.getItem(catalogStoreKey);
      if (!savedMapRaw) {
        const legacyGlobal = localStorage.getItem(MIA_DASHBOARD_SAVED_LAYOUTS_KEY);
        if (legacyGlobal) {
          savedMapRaw = legacyGlobal;
          try {
            localStorage.setItem(catalogStoreKey, legacyGlobal);
          } catch {
            // ignore
          }
        }
      }
      if (!savedMapRaw) {
        savedMapRaw = loadLegacySavedLayoutsRaw();
        if (savedMapRaw) {
          try {
            localStorage.setItem(catalogStoreKey, savedMapRaw);
          } catch {
            // ignore
          }
        }
      }
      let activeNameRaw = readActiveLayoutNameForPage(storageKey);
      if (!activeNameRaw) {
        activeNameRaw = DEFAULT_LAYOUT_NAME;
      }
      let map: SavedLayoutMap = {};
      if (savedMapRaw) {
        map = JSON.parse(savedMapRaw) as SavedLayoutMap;
      } else {
        // Backward compatibility from legacy single-layout keys (per page).
        const savedWidgetsRaw = localStorage.getItem(widgetStoreKey);
        const savedLayoutRaw = localStorage.getItem(layoutStoreKey);
        if (savedWidgetsRaw && savedLayoutRaw) {
          const legacy = sanitize(JSON.parse(savedWidgetsRaw) as WidgetInstance[], JSON.parse(savedLayoutRaw) as LayoutItem[], defaultWidgets, 1);
          map = {
            [DEFAULT_LAYOUT_NAME]: {
              widgets: legacy.widgets,
              layout: legacy.layout,
              updatedAt: Date.now(),
              version: LAYOUT_SCHEMA_VERSION,
            },
          };
        }
      }
      if (!Object.keys(map).length) {
        map = {
          [DEFAULT_LAYOUT_NAME]: {
            widgets: defaultWidgets,
            layout: toDefaultLayout(defaultWidgets),
            updatedAt: Date.now(),
            version: LAYOUT_SCHEMA_VERSION,
          },
        };
      }

      const normalizedMap: SavedLayoutMap = {};
      Object.entries(map).forEach(([name, profile]) => {
        const normalized = sanitize(profile.widgets, profile.layout, defaultWidgets, profile.version);
        normalizedMap[name] = {
          widgets: normalized.widgets,
          layout: normalized.layout,
          updatedAt: Number(profile.updatedAt || Date.now()),
          version: LAYOUT_SCHEMA_VERSION,
        };
      });

      const activeName = normalizedMap[activeNameRaw] ? activeNameRaw : Object.keys(normalizedMap)[0];
      const active = normalizedMap[activeName];
      setActiveLayoutName(activeName);
      setWidgets(active.widgets);
      setLayout(active.layout);
      setSavedLayouts(normalizedMap);
      setIsHydrated(true);
      const savedEdit = localStorage.getItem(editModeStoreKey);
      if (savedEdit === "1") {
        setEdit(true);
      } else if (savedEdit === "0") {
        setEdit(false);
      }
      setEditStoreReady(true);
      localStorage.setItem(catalogStoreKey, JSON.stringify(normalizedMap));
      localStorage.setItem(pageActiveLayoutKey, activeName);
    } catch {
      const defaultWidgets = initialWidgetsRef.current
        .filter((t) => t in WIDGETS)
        .map((type, idx) => ({
          id: `${type}-seed-${idx}`,
          type,
        }));
      setWidgets(defaultWidgets);
      setLayout(toDefaultLayout(defaultWidgets));
      setSavedLayouts({
        [DEFAULT_LAYOUT_NAME]: {
          widgets: defaultWidgets,
          layout: toDefaultLayout(defaultWidgets),
          updatedAt: Date.now(),
          version: LAYOUT_SCHEMA_VERSION,
        },
      });
      setActiveLayoutName(DEFAULT_LAYOUT_NAME);
      setIsHydrated(true);
      setEditStoreReady(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- mount hydration only; listing inner helpers would re-run too often
  }, [storageKey, catalogStoreKey]);

  useEffect(() => {
    const onDocClick = (event: MouseEvent) => {
      const target = event.target as Node | null;
      if (!target) {
        return;
      }
      if (customizationMenuRef.current?.contains(target)) {
        return;
      }
      setShowCustomizationMenu(false);
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const persist = (nextWidgets: WidgetInstance[], nextLayout: LayoutItem[]) => {
    setWidgets(nextWidgets);
    setLayout(nextLayout);
    const currentLayoutName = activeLayoutName;
    try {
      localStorage.setItem(widgetStoreKey, JSON.stringify(nextWidgets));
      localStorage.setItem(layoutStoreKey, JSON.stringify(nextLayout));
      setSavedLayouts((prev) => {
        const nextSaved: SavedLayoutMap = {
          ...prev,
          [currentLayoutName]: {
            widgets: nextWidgets,
            layout: nextLayout,
            updatedAt: Date.now(),
            version: LAYOUT_SCHEMA_VERSION,
          },
        };
        localStorage.setItem(catalogStoreKey, JSON.stringify(nextSaved));
        return nextSaved;
      });
      localStorage.setItem(pageActiveLayoutKey, currentLayoutName);
    } catch {
      // Ignore persistence failures.
    }
  };

  const saveLayoutNow = () => {
    try {
      persist(widgets, layout);
      setSaveStatus("saved");
      window.setTimeout(() => setSaveStatus("idle"), 1400);
    } catch {
      // Ignore persistence failures.
    }
  };

  useEffect(() => {
    if (!isHydrated || !editStoreReady) {
      return;
    }
    try {
      localStorage.setItem(editModeStoreKey, edit ? "1" : "0");
    } catch {
      // Ignore persistence failures.
    }
  }, [edit, editModeStoreKey, editStoreReady, isHydrated]);

  useEffect(() => {
    setEditModeSwipeLock(edit);
    return () => setEditModeSwipeLock(false);
  }, [edit, setEditModeSwipeLock]);

  useEffect(() => {
    const flush = () => {
      try {
        const raw = localStorage.getItem(catalogStoreKey);
        const base: SavedLayoutMap = raw ? (JSON.parse(raw) as SavedLayoutMap) : {};
        const nextSaved: SavedLayoutMap = {
          ...base,
          [activeLayoutName]: {
            widgets,
            layout,
            updatedAt: Date.now(),
            version: LAYOUT_SCHEMA_VERSION,
          },
        };
        localStorage.setItem(widgetStoreKey, JSON.stringify(widgets));
        localStorage.setItem(layoutStoreKey, JSON.stringify(layout));
        localStorage.setItem(pageActiveLayoutKey, activeLayoutName);
        localStorage.setItem(catalogStoreKey, JSON.stringify(nextSaved));
      } catch {
        // Ignore persistence failures.
      }
    };
    window.addEventListener("beforeunload", flush);
    return () => window.removeEventListener("beforeunload", flush);
  }, [activeLayoutName, catalogStoreKey, layout, layoutStoreKey, pageActiveLayoutKey, widgetStoreKey, widgets]);

  const saveAsNewLayout = () => {
    const name = (window.prompt("Layout name:", activeLayoutName) || "").trim();
    if (!name) {
      return;
    }
    // Commit current widgets/layout to the active slot first (functional update avoids stale
    // savedLayouts from a render before the last persist() completed).
    const profile: SavedLayoutProfile = {
      widgets: [...widgets],
      layout: [...layout],
      updatedAt: Date.now(),
      version: LAYOUT_SCHEMA_VERSION,
    };
    setSavedLayouts((prev) => {
      const nextSaved: SavedLayoutMap = {
        ...prev,
        [activeLayoutName]: profile,
        [name]: { ...profile, updatedAt: Date.now() },
      };
      try {
        localStorage.setItem(catalogStoreKey, JSON.stringify(nextSaved));
        localStorage.setItem(pageActiveLayoutKey, name);
        localStorage.setItem(widgetStoreKey, JSON.stringify(profile.widgets));
        localStorage.setItem(layoutStoreKey, JSON.stringify(profile.layout));
      } catch {
        // Ignore persistence failures.
      }
      return nextSaved;
    });
    setActiveLayoutName(name);
  };

  const selectSavedLayout = (name: string) => {
    const profile = savedLayouts[name];
    if (!profile) {
      return;
    }
    isApplyingLayoutRef.current = true;
    setActiveLayoutName(name);
    setWidgets(profile.widgets);
    setLayout(profile.layout);
    try {
      localStorage.setItem(pageActiveLayoutKey, name);
      localStorage.setItem(widgetStoreKey, JSON.stringify(profile.widgets));
      localStorage.setItem(layoutStoreKey, JSON.stringify(profile.layout));
    } catch {
      // Ignore persistence failures.
    }
    window.setTimeout(() => {
      isApplyingLayoutRef.current = false;
    }, 0);
  };

  const deleteActiveLayout = () => {
    const names = Object.keys(savedLayouts);
    if (names.length <= 1) {
      return;
    }
    const confirmed = window.confirm(`Delete layout "${activeLayoutName}"?`);
    if (!confirmed) {
      return;
    }
    const next = { ...savedLayouts };
    delete next[activeLayoutName];
    const fallback = Object.keys(next)[0];
    setSavedLayouts(next);
    selectSavedLayout(fallback);
    try {
      localStorage.setItem(catalogStoreKey, JSON.stringify(next));
    } catch {
      // Ignore persistence failures.
    }
  };

  const nextStackY = (items: LayoutItem[]) => {
    return items.reduce((maxY, item) => Math.max(maxY, Number(item.y) + Number(item.h)), 0);
  };

  const addWidget = (type: WidgetType, position?: { x?: number; y?: number }, sourceLayout?: LayoutItem[]) => {
    const id = `${type}-${Date.now()}`;
    const baseLayoutRaw = Array.isArray(sourceLayout) && sourceLayout.length ? sourceLayout : layout;
    const baseLayout = baseLayoutRaw.filter((item) => item.i !== "__dropping__");
    const targetY = Number.isFinite(position?.y as number) ? Number(position?.y) : nextStackY(baseLayout);
    const size = minWidgetSize(type);
    const nextWidgets = [...widgets, { id, type }];
    const nextLayout = [
      ...baseLayout,
      {
        i: id,
        x: Math.max(0, Number(position?.x ?? 0)),
        y: Math.max(0, targetY),
        w: size.w,
        h: size.h,
        minW: size.w,
        minH: size.h,
      },
    ];
    persist(nextWidgets, nextLayout);
    setShowLibrary(false);
  };

  const addWidgetFromDragEvent = (event: DragEvent, position?: { x?: number; y?: number }, fallbackLayout?: LayoutItem[]) => {
    const dt = (event as any)?.dataTransfer || (event as any)?.nativeEvent?.dataTransfer;
    const fromCustom = (dt?.getData?.("application/x-mia-widget") || "") as WidgetType;
    const fromPlain = (dt?.getData?.("text/plain") || "") as WidgetType;
    const widgetType = (fromCustom || fromPlain || dragWidgetType || "") as WidgetType;
    if (!widgetType || !(widgetType in WIDGETS)) {
      return false;
    }
    addWidget(widgetType, position, fallbackLayout || layout);
    setDragWidgetType(null);
    setIsDragOverGrid(false);
    return true;
  };

  const resetLayout = () => {
    const confirmed = window.confirm(
      "Reset ALL saved dashboard layouts on every page (home, strategy, sim, …)? Cached chart/API data is kept. The page will reload.",
    );
    if (!confirmed) {
      return;
    }
    clearAllMiaDashboardLayoutKeys();
    window.location.reload();
  };

  const removeWidget = (id: string) => {
    const nextWidgets = widgets.filter((w) => w.id !== id);
    const nextLayout = layout.filter((l) => l.i !== id);
    persist(nextWidgets, nextLayout);
  };

  const onLayoutChange = (nextLayout: readonly LayoutItem[]) => {
    if (!isHydrated || isApplyingLayoutRef.current || !widgets.length || !nextLayout.length) {
      return;
    }
    const validIds = new Set(widgets.map((w) => w.id));
    const widgetById = new Map(widgets.map((w) => [w.id, w.type] as const));
    const normalized = nextLayout
      .filter((item) => validIds.has(item.i))
      .map((item) => {
        const widgetType = (widgetById.get(item.i) || "chart") as WidgetType;
        const minSize = minWidgetSize(widgetType);
        return {
          i: item.i,
          x: Math.max(0, Number(item.x) || 0),
          y: Math.max(0, Number(item.y) || 0),
          w: Math.max(minSize.w, Number(item.w) || minSize.w),
          h: Math.max(minSize.h, Number(item.h) || minSize.h),
          minW: minSize.w,
          minH: minSize.h,
        };
      });
    if (!normalized.length) {
      return;
    }
    persist(widgets, normalized);
  };

  // react-grid-layout touches `window` during render — do not mount it until client hydration completes.
  if (!isHydrated) {
    return (
      <div className="pointer-events-none flex min-h-0 w-full min-w-0 flex-1 flex-col">
        <div className="flex min-h-[min(70vh,520px)] min-w-0 flex-1 flex-col rounded-xl border border-gray-800/80 bg-[#0B0F1A] p-4">
          <div className="mb-3 flex gap-2">
            <div className="h-10 w-10 animate-pulse rounded-xl bg-[#121826]" />
            <div className="h-10 w-10 animate-pulse rounded-xl bg-[#121826]" />
          </div>
          <div className="min-h-0 flex-1 animate-pulse rounded-xl bg-[#121826]/40" />
        </div>
      </div>
    );
  }

  return (
    <div className="pointer-events-none flex min-h-0 w-full min-w-0 flex-1 flex-col">
      <div onContextMenu={(e) => e.preventDefault()} className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="pointer-events-auto mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div ref={customizationMenuRef} className="relative flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowCustomizationMenu((prev) => !prev)}
              aria-label="Customisation"
              className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#121826] hover:bg-[#1b2438]"
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- small static toolbar icon */}
              <img
                src="/customisation-brush.png"
                alt=""
                width={22}
                height={22}
                className="pointer-events-none h-[22px] w-[22px] object-contain"
                aria-hidden
              />
            </button>
            <button
              type="button"
              onClick={() => setShowLibrary((prev) => !prev)}
              aria-label={showLibrary ? "Hide widget library" : "Show widget library"}
              className={`flex h-10 w-10 items-center justify-center rounded-xl text-2xl font-light leading-none transition-colors ${
                showLibrary ? "bg-blue-600 text-white hover:bg-blue-500" : "bg-[#121826] text-white hover:bg-[#1b2438]"
              }`}
            >
              +
            </button>
            <InstallButton />
            {showCustomizationMenu ? (
              <div className="absolute left-0 top-10 z-40 flex w-44 flex-col gap-2 rounded-lg border border-[#1f2b45] bg-[#0B0F1A] p-2 shadow-xl shadow-black/50">
                <button
                  type="button"
                  onClick={() => setEdit((prev) => !prev)}
                  className={`rounded px-3 py-2 text-left text-sm ${edit ? "bg-blue-600 hover:bg-blue-500" : "bg-gray-700 hover:bg-gray-600"}`}
                >
                  {edit ? "Edit Mode: ON" : "Edit Mode: OFF"}
                </button>
                <button type="button" onClick={resetLayout} className="rounded bg-gray-700 px-3 py-2 text-left text-sm hover:bg-gray-600">
                  Reset Layout
                </button>
                <button type="button" onClick={saveAsNewLayout} className="rounded bg-sky-700 px-3 py-2 text-left text-sm hover:bg-sky-600">
                  Save As New
                </button>
                <button type="button" onClick={saveLayoutNow} className="rounded bg-emerald-700 px-3 py-2 text-left text-sm hover:bg-emerald-600">
                  Save Layout
                </button>
                <button type="button" onClick={deleteActiveLayout} className="rounded bg-rose-700 px-3 py-2 text-left text-sm hover:bg-rose-600">
                  Delete Layout
                </button>
                <select
                  value={activeLayoutName}
                  onChange={(e) => selectSavedLayout(e.target.value)}
                  className="rounded bg-[#121826] px-2 py-2 text-sm"
                >
                  {Object.keys(savedLayouts)
                    .sort()
                    .map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                </select>
              </div>
            ) : null}
          </div>
        </div>
        {saveStatus === "saved" ? <span className="text-xs text-emerald-300">Saved</span> : null}
      </div>

      <div
        className={`pointer-events-none grid min-h-0 flex-1 grid-cols-1 gap-4 ${showLibrary ? "lg:grid-cols-[220px_1fr]" : "lg:grid-cols-1"}`}
      >
        {showLibrary ? (
          <div className="pointer-events-auto min-h-0 min-w-0">
            <WidgetLibrary onDragWidgetStart={setDragWidgetType} onAddWidget={(type) => addWidget(type)} />
          </div>
        ) : null}
        <div
          className={`relative min-h-0 min-w-0 ${
            edit ? "pointer-events-auto mia-dashboard-edit" : showLibrary ? "pointer-events-auto" : "pointer-events-none"
          }`}
          onDragEnter={() => setIsDragOverGrid(true)}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragOverGrid(true);
          }}
          onDragLeave={(e) => {
            const nextTarget = e.relatedTarget as Node | null;
            if (!nextTarget || !e.currentTarget.contains(nextTarget)) {
              setIsDragOverGrid(false);
            }
          }}
          onDrop={(e) => {
            e.preventDefault();
            if ((e.target as HTMLElement | null)?.closest(".react-grid-layout")) {
              return;
            }
            addWidgetFromDragEvent(e.nativeEvent as unknown as DragEvent, undefined, layout);
            setIsDragOverGrid(false);
          }}
        >
          {isDragOverGrid ? (
            <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center rounded-xl border-2 border-dashed border-blue-400 bg-blue-500/10">
              <div className="rounded bg-[#0B0F1A]/90 px-4 py-2 text-sm text-blue-200">Drop here</div>
            </div>
          ) : null}
          <GridOverlay
            show={edit}
            width={width}
            cols={GRID_COLS}
            rowHeight={GRID_ROW_HEIGHT}
            margin={GRID_MARGIN}
            containerPadding={GRID_PADDING}
          />
          <GridLayout
          className={`layout ${edit ? "" : "mia-grid-swipe-through"}`}
          layout={layout}
          cols={GRID_COLS}
          width={width}
          rowHeight={GRID_ROW_HEIGHT}
          margin={GRID_MARGIN}
          containerPadding={GRID_PADDING}
          useCSSTransforms={!edit}
          resizeHandles={
            edit ? (["s", "w", "e", "n", "se", "sw", "ne", "nw"] as const) : undefined
          }
          onLayoutChange={onLayoutChange}
          onResize={(_currentLayout: readonly LayoutItem[], _oldItem: LayoutItem | null, newItem: LayoutItem | null) => {
            if (!edit || !newItem) {
              return;
            }
            // Integer grid units — matches react-grid-layout cell quantization.
            newItem.w = Math.max(1, Math.round(Number(newItem.w) || 1));
            newItem.h = Math.max(1, Math.round(Number(newItem.h) || 1));
            newItem.x = Math.max(0, Math.round(Number(newItem.x) || 0));
            newItem.y = Math.max(0, Math.round(Number(newItem.y) || 0));
          }}
          draggableHandle=".mia-widget-drag-handle"
          draggableCancel="button, input, textarea, select, canvas, iframe, a, [data-no-drag]"
          isDraggable={edit}
          isResizable={edit}
          compactType="vertical"
          preventCollision={false}
          isDroppable
          droppingItem={{
            i: "__dropping__",
            x: 0,
            y: 0,
            w: dragWidgetType ? minWidgetSize(dragWidgetType).w : 2,
            h: dragWidgetType ? minWidgetSize(dragWidgetType).h : 2,
          }}
          onDrop={(currentLayout: readonly LayoutItem[], item: LayoutItem | undefined, event: Event) => {
            const added = addWidgetFromDragEvent(
              event as DragEvent,
              { x: item?.x, y: item?.y },
              (currentLayout as LayoutItem[]) || layout,
            );
            if (!added) {
              const fallbackY = nextStackY((currentLayout as LayoutItem[]) || layout);
              const fallbackType = dragWidgetType;
              if (fallbackType && fallbackType in WIDGETS) {
                addWidget(fallbackType, { x: item?.x, y: item?.y ?? fallbackY }, (currentLayout as LayoutItem[]) || layout);
                setDragWidgetType(null);
              }
            }
            setIsDragOverGrid(false);
          }}
        >
          {widgets.map((w) => {
            const def = WIDGETS[w.type];
            if (!def) {
              return (
                <div
                  key={w.id}
                  className="flex flex-col rounded-xl border border-red-900/50 bg-[#121826] p-3 text-xs text-red-300"
                >
                  Unknown widget: {String(w.type)}
                </div>
              );
            }
            return (
            <div
              key={w.id}
              className={`group flex h-full min-h-0 flex-col rounded-xl border border-gray-700 bg-[#121826] p-3 shadow-lg shadow-blue-500/10 hover:border-blue-500 ${
                edit ? "" : "transition-all duration-200"
              }`}
            >
              <div
                className={`mb-2 flex min-h-[36px] flex-shrink-0 items-center gap-2 ${edit ? "relative z-20" : ""}`}
              >
                <div className="mia-widget-drag-handle min-w-0 flex-1 cursor-grab select-none text-sm text-gray-400 active:cursor-grabbing">
                  {def.name}
                </div>
                <button
                  type="button"
                  onClick={() => removeWidget(w.id)}
                  className="mia-widget-remove-btn shrink-0 rounded px-2 text-sm text-red-300 opacity-0 transition-opacity duration-200 hover:bg-red-900/40 focus-visible:opacity-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-red-400/80 group-hover:opacity-100 [@media(hover:none)]:opacity-100"
                  aria-label={`Remove ${def.name}`}
                >
                  x
                </button>
              </div>
              <div className="min-h-0 flex-1" {...(edit ? { "data-no-drag": "" as const } : {})}>
                {def.render(context)}
              </div>
            </div>
            );
          })}
          </GridLayout>
        </div>
      </div>
    </div>
    </div>
  );
}
