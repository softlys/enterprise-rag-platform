import { test, expect, type Page } from "@playwright/test";
import { randomBytes } from "node:crypto";
import path from "node:path";
import type { Base, Doc } from "../lib/types";

const headers = { "x-folio-request": "1" };
const sampleEmail = "demo.admin@example.test";
const question = "When should we trigger a release rollback?";
const cases = [
  {
    question,
    expected_answer:
      "An error rate above 2% for five minutes or confirmed data loss requires rollback.",
    sources: ["Release policy.pdf", "Incident playbook.docx"],
  },
  {
    question: "How quickly must we acknowledge a P1 incident?",
    expected_answer: "Acknowledge every P1 incident within five minutes.",
    sources: ["Incident playbook.docx"],
  },
  {
    question: "What is the canary deployment traffic share?",
    expected_answer: "Send 5% of traffic to a canary deployment.",
    sources: ["Release policy.pdf"],
  },
  {
    question: "How long do we keep telemetry?",
    expected_answer: "Keep raw telemetry for fourteen days.",
    sources: ["Retention schedule.md"],
  },
  {
    question: "What is the release blackout window?",
    expected_answer: "Friday 18:00 to Monday 08:00 UTC.",
    sources: ["Change windows.csv"],
  },
  {
    question: "What needs a second reviewer?",
    expected_answer: "Every schema migration needs a second reviewer.",
    sources: ["Review guidelines.md"],
  },
];
async function capture(page: Page, name: string) {
  if (process.env.CAPTURE_DOCS !== "1") return;
  await page.evaluate(() => document.fonts.ready);
  await page.mouse.move(1, 1);
  await page.screenshot({ path: "../docs/assets/" + name + ".png", animations: "disabled" });
}

test("administrator journey with a real index and source-backed answers", async ({ page }) => {
  const errorMessages: string[] = [];
  page.on("pageerror", (error) => errorMessages.push(error.message));
  const call = async (method: string, url: string, data?: unknown) => {
    const response = await page.request.fetch("/api" + url, { method, headers, data });
    expect(response.ok(), method + " " + url + " returned " + response.status()).toBeTruthy();
    return response.status() === 204 ? undefined : response.json();
  };
  const state = await call("GET", "/auth/status");
  if (state.initialized && (!process.env.E2E_EMAIL || !process.env.E2E_PASSWORD))
    throw new Error(
      "Use an empty test database or set E2E_EMAIL and E2E_PASSWORD for a disposable workspace.",
    );
  if (process.env.CAPTURE_DOCS === "1" && state.initialized)
    throw new Error("Documentation captures require an empty database.");
  const email = state.initialized ? process.env.E2E_EMAIL! : sampleEmail;
  const password = state.initialized ? process.env.E2E_PASSWORD! : randomBytes(24).toString("hex");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const title = (name: string) => page.getByRole("heading", { name, exact: true });
  await page.goto("/");
  const signIn = async () => {
    await page.getByLabel("Email", { exact: true }).fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
  };
  await signIn();
  if (!state.initialized) {
    if (state.requires_token)
      await page.getByLabel("Setup token").fill(process.env.E2E_SETUP_TOKEN || "");
    await button("Create administrator").click();
    await expect(title("Knowledge bases")).toBeVisible();
    await button("Sign out").click();
    await expect(button("Sign in")).toBeVisible();
    await signIn();
  }
  await button("Sign in").click();
  await expect(title("Knowledge bases")).toBeVisible();
  const cookie = (await page.context().cookies()).find((c) => c.name === "folio_session");
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe("Strict");
  const stamp = state.initialized ? " " + Date.now() : "";
  const extra = [
    [
      "Product research",
      "Discovery notes, adoption research and launch retrospectives.",
      ["Research plan", "Interview guide", "Adoption signals"],
    ],
    [
      "Data governance",
      "Classification standards, data ownership and retention rules.",
      ["Data glossary", "Classification levels", "Retention matrix", "Data stewards"],
    ],
    [
      "Team handbook",
      "Engineering onboarding, collaboration and working agreements.",
      ["New starter guide", "Working hours", "Design reviews", "Planning cadence", "Team rituals"],
    ],
  ] as const;
  for (const [name, description, titles] of extra) {
    const base: Base = await call("POST", "/bases", {
      name: name + " · Demo" + stamp,
      description,
    });
    const url = "/api/bases/" + base.id + "/documents";
    const markdown = titles
      .map(
        (title, i) =>
          "# " +
          title +
          "\n" +
          description +
          "\nSynthetic example " +
          (i + 1) +
          " for the Folio demo workspace.",
      )
      .join("\n\n");
    const result = await page.request.post(url, {
      headers,
      multipart: {
        file: { name: name + ".md", mimeType: "text/markdown", buffer: Buffer.from(markdown) },
      },
    });
    expect(result.status()).toBe(202);
  }
  await button("New base").click();
  const name = "Platform operations · Demo" + stamp;
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page
    .getByLabel("Description")
    .fill("Release policies, incident playbooks and operational standards.");
  await button("Create base").click();
  await expect(title("Documents")).toBeVisible();
  await expect(page.getByLabel("Active knowledge base")).toHaveValue(/.+/);
  const id = await page.getByLabel("Active knowledge base").inputValue();
  const basePath = "/bases/" + id;
  const files = [
    {
      name: "Retention schedule.md",
      mimeType: "text/markdown",
      buffer: Buffer.from(
        "# Storage\nKeep raw telemetry for fourteen days. Keep monthly aggregates for one year.\n\n# Source data\nExclude credentials from analytics events.",
      ),
    },
    {
      name: "Change windows.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        "Change,Window\nRelease blackout,Friday 18:00 to Monday 08:00 UTC\nDatabase maintenance,Tuesday 06:00 UTC\nWeekly updates,Wednesday 12:00 UTC",
      ),
    },
    {
      name: "Review guidelines.md",
      mimeType: "text/markdown",
      buffer: Buffer.from(
        "# Database changes\nEvery schema migration needs a second reviewer. Verify compatibility before running a migration.\n\n# Sign-off\nRecord the review decision in the release log.",
      ),
    },
    {
      name: "Service objectives.txt",
      mimeType: "text/plain",
      buffer: Buffer.from(
        "Monthly service availability must exceed 99.95 percent. The API latency target is 300 milliseconds at the 95th percentile.",
      ),
    },
    {
      name: "Deployment checklist.html",
      mimeType: "text/html",
      buffer: Buffer.from(
        "<h1>Preflight</h1><p>Confirm the rollback plan and appoint a deployment owner before each rollout.</p>",
      ),
    },
  ];
  for (const file of files) {
    const result = await page.request.post("/api" + basePath + "/documents", {
      headers,
      multipart: { file },
    });
    expect(result.status()).toBe(202);
  }
  await button("Upload files").click();
  await page
    .getByLabel("Document files")
    .setInputFiles(
      ["Release policy.pdf", "Incident playbook.docx"].map((f) =>
        path.resolve("tests/fixtures", f),
      ),
    );
  await button("Upload and index").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect
    .poll(
      async () =>
        ((await call("GET", basePath + "/documents")) as Doc[]).filter(
          (d) => d.status === "indexed",
        ).length,
      { timeout: 35000 },
    )
    .toBe(7);
  const docs: Doc[] = await call("GET", basePath + "/documents");
  for (const d of docs) {
    const collection = /Release|Deployment|Change/.test(d.filename)
      ? "Delivery"
      : /Incident|Service/.test(d.filename)
        ? "Reliability"
        : "Standards";
    await call("PATCH", "/documents/" + d.id, { collection });
  }
  await button("Refresh documents").click();
  await expect(page.getByText("Reliability", { exact: true })).toHaveCount(2);
  await capture(page, "documents");
  await button("Release policy.pdf").click();
  await expect(title("indexed")).toBeVisible();
  await capture(page, "processing");
  await button("Inspect chunks").click();
  await expect(page.getByText(/Trigger a release rollback when/)).toBeVisible();
  await button("Close").click();
  await button("Knowledge bases").click();
  await page.reload();
  await expect(button(name)).toBeVisible();
  await capture(page, "knowledge-bases");
  await button("Retrieval").click();
  await page.getByLabel("Retrieval query").fill(question);
  await button("Search").click();
  await expect(page.getByText(/Ranked chunks/)).toBeVisible();
  await capture(page, "retrieval");
  await button("Assistant").click();
  await page.getByLabel("Ask a question").fill(question);
  await button("Send question").click();
  await expect(button("Helpful")).toBeVisible();
  await expect(page.locator(".answer")).toContainText("rollback");
  await expect(page.locator(".citation").first()).toBeVisible();
  await button("Helpful").click();
  await expect(button("Helpful")).toHaveAttribute("aria-pressed", "true");
  await page.getByLabel("Ask a question").fill("How quickly must we acknowledge a P1 incident?");
  await button("Send question").click();
  await expect(button("Helpful")).toHaveCount(2);
  await expect(page.locator(".answer").last()).toContainText("five minutes");
  await page.locator(".answer").last().getByRole("button").first().click();
  await expect(page.locator(".source-card.open")).toContainText("Acknowledge every P1");
  await capture(page, "chat");
  await button("Inspect chunk").click();
  await expect(page.locator(".chunk.focus")).toBeVisible();
  await button("Close").click();
  await page.setViewportSize({ width: 390, height: 844 });
  await button("Hide sources").click();
  await button("Show sources").click();
  await expect(button("Inspect chunk")).toBeVisible();
  await button("Hide sources").click();
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 940 });
  const dataset = cases.map(({ sources, ...item }) => ({
    ...item,
    expected_document_ids: sources.map((n) => docs.find((d) => d.filename === n)!.id),
  }));
  await call("POST", basePath + "/evaluations", {
    name: "Dense baseline",
    mode: "dense",
    top_k: 1,
    threshold: 0.23,
    cases: dataset,
  });
  await button("Evaluations").click();
  await expect(page.getByText("Dense baseline", { exact: true }).last()).toBeVisible();
  await button("New run").click();
  await page.getByLabel("Run name").fill("Hybrid retrieval");
  await page.getByLabel("Retrieval strategy").selectOption("hybrid");
  await page.getByLabel("Top K").fill("3");
  await page.getByLabel("Minimum cosine similarity").fill("0");
  await button("Reuse selected cases").click();
  await button("Run evaluation").click();
  await expect(page.getByText("Hybrid retrieval", { exact: true }).last()).toBeVisible({
    timeout: 30000,
  });
  await capture(page, "evaluations");
  await button("Assistant").click();
  await button("Delete conversation").click();
  await button("Delete permanently").click();
  await expect(title("New conversation")).toBeVisible();
  await button("Sign out").click();
  await expect(button("Sign in")).toBeVisible();
  expect(errorMessages).toEqual([]);
});
