import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

test("demo incident requires acknowledgment and a recovery note", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Demo data", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "Database connection exhaustion" })
    .click();
  const panel = page.getByRole("dialog");
  await expect(panel.getByText("Root cause analysis")).toBeVisible();
  await expect(panel.getByText("Recommendations")).toBeVisible();
  await panel.getByRole("button", { name: "Acknowledge incident" }).click();
  const resolve = panel.getByRole("button", { name: "Resolve incident" });
  await expect(resolve).toBeDisabled();
  await panel.getByLabel("Resolution note").fill("Verified database recovery");
  await resolve.click();
  await expect(
    panel.getByText("Verified database recovery", { exact: false }),
  ).toBeVisible();
  await panel.getByLabel("Close incident").click();
  await expect(
    page.getByRole("button", { name: "Database connection exhaustion" }),
  ).toHaveCount(0);
});

test("live sign-in and SSE", async ({ page }) => {
  test.skip(
    process.env.LIVE_CONSOLE !== "1",
    "Requires local Keycloak and Spring",
  );
  await page.goto("/#login");
  await page.getByText("Continue with Keycloak").click();
  await page.waitForURL("http://127.0.0.1:8180/realms/sentinelops/**");
  await page.locator("#username").fill("engineer");
  await page
    .locator("#password")
    .fill(readFileSync("../.secrets/sentinelops-engineer", "utf8").trim());
  await page.locator("#kc-login").click();
  await expect(page.getByText("Live", { exact: true })).toBeVisible({
    timeout: 15000,
  });
  await page.getByTitle("Services").click();
  await expect(
    page.getByRole("heading", { name: "Monitored services" }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("admin can inspect local endpoint training progress", async ({ page }) => {
  test.skip(
    process.env.LIVE_CONSOLE !== "1",
    "Requires local Keycloak and Spring",
  );
  await page.goto("/#login");
  await page.getByText("Continue with Keycloak").click();
  await page.waitForURL("http://127.0.0.1:8180/realms/sentinelops/**");
  await page.locator("#username").fill("admin");
  await page
    .locator("#password")
    .fill(readFileSync("../.secrets/sentinelops-admin", "utf8").trim());
  await page.locator("#kc-login").click();
  await expect(
    page.getByRole("heading", { name: "Endpoint monitoring" }),
  ).toBeVisible({ timeout: 15000 });
  await expect(page.getByLabel("Project name")).toBeVisible();
  await expect(
    page.locator(".monitors tbody tr").filter({ hasText: "incident-service" }),
  ).toHaveCount(0);
  await page.getByLabel("Showing").selectOption("all");
  await expect(page.getByLabel("Endpoint URL")).toBeVisible();
  await expect(
    page.locator(".monitors tbody tr").filter({ hasText: "incident-service" }),
  ).toContainText(/Rules|Forest/);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("new storefront form submits one atomic project registration", async ({
  page,
}) => {
  test.skip(process.env.LIVE_CONSOLE !== "1", "Requires local Keycloak");
  await page.route("**/api/v1/monitors", (route) =>
    route.fulfill({ json: { items: [], origins: "", publicHttps: true } }),
  );
  let submitted: unknown;
  await page.route("**/api/v1/monitors/projects", (route) => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ status: 201, json: { sourceId: "test" } });
  });
  await page.goto("/#login");
  await page.getByText("Continue with Keycloak").click();
  await page.waitForURL("http://127.0.0.1:8180/realms/sentinelops/**");
  await page.locator("#username").fill("admin");
  await page
    .locator("#password")
    .fill(readFileSync("../.secrets/sentinelops-admin", "utf8").trim());
  await page.locator("#kc-login").click();
  await page.getByLabel("Project name").fill("Acme Store");
  await page
    .getByLabel("Endpoint URL")
    .fill("https://store.example.org/health");
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText(/Connected. The first check/)).toBeVisible();
  expect(submitted).toEqual({
    source: { name: "Acme Store", resourceId: "acme-store" },
    kind: "http",
    url: "https://store.example.org/health",
  });
});

test("shop usage refreshes on Overview and Services", async ({ page }) => {
  test.skip(
    process.env.LIVE_SHOP !== "1",
    "Requires the registered local Fieldwork Coffee shop and SentinelOps",
  );
  await page.goto("/#login");
  await page.getByText("Continue with Keycloak").click();
  await page.waitForURL("http://127.0.0.1:8180/realms/sentinelops/**");
  await page.locator("#username").fill("engineer");
  await page
    .locator("#password")
    .fill(readFileSync("../.secrets/sentinelops-engineer", "utf8").trim());
  await page.locator("#kc-login").click();
  const panel = page.getByRole("region", {
    name: "Fieldwork Coffee live usage",
  });
  await expect(panel.getByText(/Live ·/)).toBeVisible({ timeout: 15000 });
  await page.getByTitle("Services").click();
  await page
    .locator(".rowtitle")
    .filter({ hasText: /fieldwork coffee/i })
    .first()
    .click();
  await expect(panel.getByText(/Live ·/)).toBeVisible();
  const stamp = await panel.getByText(/Live ·/).innerText();
  await expect(panel.getByText(/Live ·/)).not.toHaveText(stamp, {
    timeout: 8000,
  });
  await expect(panel.locator(".recharts-line-curve")).toHaveCount(2);
  await expect(panel.locator(".shopValues")).toContainText("MiB");
  await expect(
    page.getByRole("heading", { name: "Shopping simulation" }),
  ).toHaveCount(0);
});
