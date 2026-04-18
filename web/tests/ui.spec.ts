import { test, expect, type Page } from "@playwright/test";

const HOME_STORAGE_PREFIX = "mia-home";

function collectPageIssues(page: Page) {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  return () => {
    return { consoleErrors, pageErrors };
  };
}

async function waitForDashboard(page: Page) {
  await expect(page.locator(".react-grid-layout")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".react-grid-item").first()).toBeVisible();
}

async function openCustomizationMenu(page: Page) {
  await page.getByRole("button", { name: "Customisation" }).click();
}

async function ensureEditModeOn(page: Page) {
  await openCustomizationMenu(page);
  const editBtn = page.getByRole("button", { name: /Edit Mode/ });
  const label = await editBtn.textContent();
  if (label?.includes("OFF")) {
    await editBtn.click();
  }
  await expect(page.getByRole("button", { name: "Edit Mode: ON" })).toBeVisible();
}

async function openWidgetLibrary(page: Page) {
  await page.getByRole("button", { name: "Show widget library" }).click();
  await expect(page.getByRole("heading", { name: "Drag or Click To Add" })).toBeVisible();
}

/** Clear Mia dashboard keys and reload so each test starts from a deterministic layout. */
async function gotoHomeWithCleanMiaStorage(page: Page) {
  await page.goto("/");
  await page.evaluate(() => {
    for (const k of Object.keys(localStorage)) {
      if (k.startsWith("mia-")) {
        localStorage.removeItem(k);
      }
    }
  });
  await page.reload();
  await waitForDashboard(page);
}

test.describe("Mia dashboard E2E", () => {
  test("loads home dashboard without console or page errors", async ({ page }) => {
    const getIssues = collectPageIssues(page);
    await gotoHomeWithCleanMiaStorage(page);
    await new Promise((r) => setTimeout(r, 500));
    const { consoleErrors, pageErrors } = getIssues();
    expect(pageErrors, `pageErrors: ${pageErrors.join("\n")}`).toEqual([]);
    const ignorable = (t: string) =>
      /failed to fetch|networkerror|websocket|404|ECONNREFUSED/i.test(t) ||
      /Loading chunk .* failed/i.test(t);
    const badConsole = consoleErrors.filter((t) => !ignorable(t));
    expect(
      badConsole,
      `Unexpected console errors:\n${badConsole.join("\n")}`,
    ).toEqual([]);
  });

  test("add widget, drag, resize, save — layout persists after reload", async ({ page }) => {
    const getIssues = collectPageIssues(page);
    await gotoHomeWithCleanMiaStorage(page);

    const initialCount = await page.locator(".react-grid-item").count();
    expect(initialCount).toBeGreaterThan(0);

    await ensureEditModeOn(page);
    await openWidgetLibrary(page);

    await page.getByTestId("widget-library-list").getByText("Brain Panel", { exact: true }).click();
    await expect(page.locator(".react-grid-item")).toHaveCount(initialCount + 1);

    const grid = page.locator(".react-grid-layout");
    const firstItem = page.locator(".react-grid-item").first();
    const dragHandle = firstItem.locator(".drag-handle").first();
    await dragHandle.dragTo(grid, {
      targetPosition: { x: 120, y: 80 },
      force: true,
    });

    const se = firstItem.locator(".react-resizable-handle-se");
    await expect(se).toBeVisible();
    const box = await se.boundingBox();
    expect(box).toBeTruthy();
    if (!box) {
      return;
    }
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 60, box.y + box.height / 2 + 40);
    await page.mouse.up();

    await page.getByRole("button", { name: "Save Layout" }).click();
    await expect(page.getByText("Saved")).toBeVisible({ timeout: 5000 });

    const beforeReload = await page.evaluate(() => localStorage.getItem(`${HOME_STORAGE_PREFIX}-widgets`));
    expect(beforeReload).toBeTruthy();

    await page.reload();
    await waitForDashboard(page);
    await expect(page.locator(".react-grid-item")).toHaveCount(initialCount + 1);

    const afterReload = await page.evaluate(() => localStorage.getItem(`${HOME_STORAGE_PREFIX}-widgets`));
    expect(afterReload).toBe(beforeReload);

    const { consoleErrors, pageErrors } = getIssues();
    expect(pageErrors).toEqual([]);
    const badConsole = consoleErrors.filter((t) => !/failed to fetch|websocket|ECONNREFUSED/i.test(t));
    expect(badConsole).toEqual([]);
  });

  test("remove widget decreases count and persists", async ({ page }) => {
    await gotoHomeWithCleanMiaStorage(page);
    await ensureEditModeOn(page);

    const countBefore = await page.locator(".react-grid-item").count();
    const firstRemove = page.locator(".react-grid-item").first().getByRole("button", { name: /^Remove / });
    await firstRemove.click();
    await expect(page.locator(".react-grid-item")).toHaveCount(countBefore - 1);

    await page.getByRole("button", { name: "Save Layout" }).click();
    await page.reload();
    await waitForDashboard(page);
    await expect(page.locator(".react-grid-item")).toHaveCount(countBefore - 1);
  });

  test("switch pages via sidebar — home layout key unchanged after visiting sim", async ({ page }) => {
    await gotoHomeWithCleanMiaStorage(page);
    await ensureEditModeOn(page);
    await page.getByRole("button", { name: "Save Layout" }).click();

    const homeWidgets = await page.evaluate(() => localStorage.getItem("mia-home-widgets"));

    await page.getByRole("button", { name: "Sim" }).click();
    await expect(page).toHaveURL(/\/simulation/);
    await expect(page.locator(".react-grid-layout")).toBeVisible({ timeout: 30_000 });

    await page.getByRole("button", { name: "Home" }).click();
    await expect(page).toHaveURL(/\//);
    await waitForDashboard(page);

    const homeWidgetsAfter = await page.evaluate(() => localStorage.getItem("mia-home-widgets"));
    expect(homeWidgetsAfter).toBe(homeWidgets);
  });

  test("shared layout library with per-page active selection", async ({ page }) => {
    await gotoHomeWithCleanMiaStorage(page);
    await ensureEditModeOn(page);
    await openCustomizationMenu(page);

    page.once("dialog", (d) => d.accept("Beta"));
    await page.getByRole("button", { name: "Save As New" }).click();

    const homeSelect = page.locator(".absolute.left-0.top-10 select");
    await expect(homeSelect).toHaveValue("Beta");

    await page.getByRole("button", { name: "Sim" }).click();
    await expect(page).toHaveURL(/\/simulation/);
    await expect(page.locator(".react-grid-layout")).toBeVisible({ timeout: 30_000 });

    await ensureEditModeOn(page);
    await openCustomizationMenu(page);
    const simSelect = page.locator(".absolute.left-0.top-10 select");
    await simSelect.selectOption("Default");
    await expect(simSelect).toHaveValue("Default");

    await page.getByRole("button", { name: "Home" }).click();
    await expect(page).toHaveURL(/\//);
    await waitForDashboard(page);
    await ensureEditModeOn(page);
    await openCustomizationMenu(page);
    await expect(page.locator(".absolute.left-0.top-10 select")).toHaveValue("Beta");

    await page.getByRole("button", { name: "Sim" }).click();
    await expect(page).toHaveURL(/\/simulation/);
    await expect(page.locator(".react-grid-layout")).toBeVisible({ timeout: 30_000 });
    await ensureEditModeOn(page);
    await openCustomizationMenu(page);
    await expect(page.locator(".absolute.left-0.top-10 select")).toHaveValue("Default");
  });

  test("mobile navigation visible on small viewport", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoHomeWithCleanMiaStorage(page);

    const mobileNav = page.locator("nav").filter({ has: page.getByRole("button", { name: "Home" }) });
    await expect(mobileNav).toBeVisible();
    await page.getByRole("button", { name: "Sim", exact: true }).click();
    await expect(page).toHaveURL(/\/simulation/);
    await expect(page.locator(".react-grid-layout")).toBeVisible({ timeout: 30_000 });
    await page.getByRole("button", { name: "Home", exact: true }).click();
    await expect(page).toHaveURL(/\//);
  });

  test("horizontal pan does not trigger a full document reload", async ({ page }) => {
    await gotoHomeWithCleanMiaStorage(page);

    let loadsAfterSetup = 0;
    page.on("load", () => {
      loadsAfterSetup += 1;
    });

    const main = page.locator("main").first();
    const b = await main.boundingBox();
    expect(b).toBeTruthy();
    if (!b) {
      return;
    }
    const startX = b.x + b.width / 2;
    const startY = b.y + 120;
    await page.mouse.move(startX, startY);
    await page.mouse.down();
    await page.mouse.move(startX - 120, startY, { steps: 8 });
    await page.mouse.up();

    await new Promise((r) => setTimeout(r, 600));
    expect(loadsAfterSetup).toBe(0);
  });

  test("install control is hidden when PWA install prompt is unavailable", async ({ page }) => {
    await gotoHomeWithCleanMiaStorage(page);
    await expect(page.getByRole("button", { name: "Install Mia app" })).toHaveCount(0);
  });
});
