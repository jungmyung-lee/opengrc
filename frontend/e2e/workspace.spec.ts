import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function checkLayout(page: Page) {
    const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    const result = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();
    expect
        .soft(
            result.violations.map((v) => ({
                rule: v.id,
                nodes: v.nodes.map((n) => [n.target, n.failureSummary]),
            })),
        )
        .toEqual([]);
}
async function signIn(page: Page) {
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/organizations$/);
    await page.getByRole("button", { name: /Kestrel Supply/ }).click();
    await expect(page).toHaveURL("/");
    await expect(
        page.getByRole("heading", { name: "Good morning, Alex" }),
    ).toBeVisible();
}
test("login, organization isolation and keyboard navigation", async ({
    page,
}) => {
    await page.goto("/login");
    await expect(page.getByLabel("Email address")).toBeVisible();
    await checkLayout(page);
    await signIn(page);
    await checkLayout(page);
    await expect(page.getByRole("button", { name: "Issues 3" })).toBeVisible();
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    await expect(
        page.getByRole("button", { name: "Expand sidebar" }),
    ).toHaveAttribute("aria-expanded", "false");
    await expect(page.getByRole("button", { name: "Issues 3" })).toBeVisible();
    await page.keyboard.press("Enter");
    await expect(
        page.getByRole("button", { name: "Collapse sidebar" }),
    ).toBeVisible();
    await page.getByLabel("Search projects").fill("Payables");
    await page.getByLabel("Switch organization").selectOption("org-northstar");
    await expect(
        page.getByText("No projects are visible in this workspace."),
    ).toBeVisible();
    await expect(page.getByLabel("Search projects")).toHaveValue("");
    await expect(page.getByText(/FY26 Procurement/)).toHaveCount(0);
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);
});

test("phone navigation, project form, focus restoration and project team", async ({
    page,
}) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/login");
    await signIn(page);
    await expect(page.locator(".chart-box svg").first()).toBeVisible();
    await expect(page.locator(".pie-box svg").first()).toBeVisible();
    await expect(
        page.getByRole("heading", { name: "Audit portfolio" }),
    ).toBeVisible();
    const portfolio = page.locator(".portfolio-panel .table-scroll");
    expect(
        await portfolio.evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBeLessThanOrEqual(0);
    await checkLayout(page);
    const menu = page.getByRole("button", { name: "Open navigation" });
    await menu.click();
    await expect(
        page.getByRole("dialog", { name: "Workspace navigation" }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(menu).toBeFocused();
    await menu.click();
    await page.getByRole("button", { name: "Projects", exact: true }).click();
    const open = page.getByRole("button", { name: "New project" });
    await open.click();
    const project = page.getByRole("dialog", { name: "Create audit project" });
    await expect(project.getByLabel("Project name")).toBeFocused();
    await checkLayout(page);
    await page.keyboard.press("Escape");
    await expect(open).toBeFocused();
    await open.click();
    await project.getByLabel("Project name").fill("Mobile audit");
    await project.getByLabel("Project type").selectOption("it");
    await project.getByLabel(/System name/).fill("Directory");
    await project.getByRole("button", { name: "Create project" }).click();
    await page
        .getByRole("button", { name: "Manage team for Mobile audit" })
        .click();
    await checkLayout(page);
    await page.getByLabel("Assign a member").selectOption("m-kai");
    await page.getByRole("button", { name: "Assign to project" }).click();
    await expect(
        page.getByRole("button", { name: "Remove Kai Evans" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Done" }).click();
    await checkLayout(page);
});

test("tablet membership changes, last admin protection and local reset", async ({
    page,
}) => {
    await page.setViewportSize({ width: 960, height: 1024 });
    await page.goto("/login");
    await page.getByLabel("Email address").fill("sam@kestrel.demo");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL("/");
    const menu = page.getByRole("button", { name: "Open navigation" });
    const members = page.getByRole("button", { name: "Members", exact: true });
    await menu.click();
    await members.click();
    await expect(
        page.getByRole("heading", { name: "Organization members" }),
    ).toBeVisible();
    await checkLayout(page);

    const dialog = page.getByRole("dialog", { name: "Manage membership" });
    async function deactivate(name: string) {
        await page.getByRole("button", { name: `Manage ${name}` }).click();
        await dialog.getByLabel("Change").selectOption("INACTIVE");
        await dialog.getByLabel("Reason").fill("Access review");
        await dialog.getByRole("button", { name: "Save change" }).click();
    }
    await deactivate("Sam Kim");
    await expect(dialog.getByRole("alert")).toContainText(
        "at least one active admin",
    );
    await checkLayout(page);
    await page.keyboard.press("Escape");
    await deactivate("Jordan Lee");
    const row = page.getByRole("row").filter({ hasText: "Jordan Lee" });
    await expect(row).toContainText("Inactive");
    await page.getByRole("button", { name: "Reset demo data" }).click();
    await expect(
        page.getByRole("heading", { name: "Good morning, Sam" }),
    ).toBeVisible();
    await menu.click();
    await members.click();
    await expect(row).toContainText("Active");
});
