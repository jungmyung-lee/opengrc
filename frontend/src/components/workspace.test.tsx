// @vitest-environment jsdom
import {
    cleanup,
    fireEvent,
    render,
    screen,
    within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StrictMode } from "react";
import { ApiError } from "@/lib/api/http";
import { Providers } from "./providers";
import { SessionGate } from "@/features/auth/session-gate";
import { demoClient } from "@/lib/api/mock";
// jsdom has no layout engine. The browser suite exercises the real charts.
vi.mock("recharts", async (original) => ({
    ...(await original<typeof import("recharts")>()),
    ResponsiveContainer: () => null,
}));
vi.mock("next/navigation", () => ({
    useRouter: () => ({ replace: vi.fn() }),
    usePathname: () => "/",
}));
async function enter() {
    await demoClient.demo!.preview("m-alex");
    render(
        <Providers>
            <SessionGate client={demoClient} />
        </Providers>,
    );
    await screen.findByRole("button", { name: "View projects" });
}

beforeEach(() => {
    for (const store of ["localStorage", "sessionStorage"]) {
        const items = new Map<string, string>();
        vi.stubGlobal(store, {
            getItem: (key: string) => items.get(key) ?? null,
            setItem: (k: string, v: string) => items.set(k, v),
            removeItem: (k: string) => items.delete(k),
        });
    }
    HTMLDialogElement.prototype.showModal = function () {
        this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
        this.open = false;
    };
});

afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
});

describe("session and membership selection", () => {
    it("requires an organization for a dual member and signs out", async () => {
        render(
            <StrictMode>
                <Providers>
                    <SessionGate client={demoClient} />
                </Providers>
            </StrictMode>,
        );
        const login = await screen.findByRole("button", { name: "Sign in" });
        fireEvent.click(login);
        fireEvent.click(
            await screen.findByRole("button", { name: /Kestrel Supply/ }),
        );
        await screen.findByRole("button", { name: "View projects" });
        fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
        await screen.findByRole("button", { name: "Sign in" });
        expect(await demoClient.session()).toBeNull();
    });
    it("selects a single active membership and refuses another user's organization", async () => {
        const session = await demoClient.login({
            email: "sam@kestrel.demo",
            password: "demo",
        });
        expect(session.activeId).toBe("m-sam");
        await expect(
            demoClient.selectAccount("m-alex-n"),
        ).rejects.toMatchObject({ status: 403 });
        await expect(
            demoClient.login({
                email: "taylor@kestrel.demo",
                password: "demo",
            }),
        ).rejects.toMatchObject({ status: 403 });
        await expect(demoClient.demo!.preview("m-casey")).rejects.toMatchObject(
            { status: 403 },
        );
    });
    it("returns to login when a workspace request reports expiry", async () => {
        await demoClient.demo!.preview("m-sam");
        render(
            <Providers>
                <SessionGate
                    client={{
                        ...demoClient,
                        workspace: async () => {
                            throw new ApiError(401);
                        },
                    }}
                />
            </Providers>,
        );
        await screen.findByRole("button", { name: "Sign in" });
        expect(screen.getByRole("alert").textContent).toMatch(/expired/);
    });
    it("shows a permission failure without returning demo records", async () => {
        await demoClient.demo!.preview("m-sam");
        render(
            <Providers>
                <SessionGate
                    client={{
                        ...demoClient,
                        workspace: async () => {
                            throw new ApiError(403);
                        },
                    }}
                />
            </Providers>,
        );
        expect((await screen.findByRole("alert")).textContent).toMatch(
            /permission/,
        );
        expect(screen.queryByRole("table")).toBeNull();
    });
});

describe("workspace navigation", () => {
    it("adds a project team member and reflects it in the register", async () => {
        await enter();
        fireEvent.click(screen.getByRole("button", { name: "View projects" }));
        fireEvent.click(
            screen.getByRole("button", { name: /Manage team for FY26/ }),
        );
        const dialog = within(
            screen.getByRole("dialog", { name: "Manage project team" }),
        );
        fireEvent.change(
            dialog.getByRole("combobox", { name: "Assign a member" }),
            { target: { value: "m-kai" } },
        );
        fireEvent.click(
            dialog.getByRole("button", { name: "Assign to project" }),
        );
        expect(
            await dialog.findByRole("button", { name: "Remove Kai Evans" }),
        ).toBeTruthy();
        fireEvent.click(dialog.getByRole("button", { name: "Done" }));
        expect(
            screen.getByRole("button", { name: /Manage team for FY26/ })
                .textContent,
        ).toContain("(3)");
    });
    it("hides project creation for auditors and the entire portfolio for business users", async () => {
        await enter();
        fireEvent.change(screen.getByLabelText("Choose active demo account"), {
            target: { value: "m-jordan" },
        });
        await screen.findByText("Good morning, Jordan");
        fireEvent.click(screen.getByRole("button", { name: "View projects" }));
        expect(
            screen.queryByRole("button", { name: "New project" }),
        ).toBeNull();
        fireEvent.change(screen.getByLabelText("Choose active demo account"), {
            target: { value: "m-riley" },
        });
        await screen.findByText("Good morning, Riley");
        expect(screen.queryByRole("button", { name: "Projects" })).toBeNull();
        expect(screen.queryByLabelText("Search projects")).toBeNull();
        expect(
            screen.queryByText("Update aged invoice approval workflow"),
        ).toBeNull();
    });
    it("replaces fields and persists the selected scale and testing round", async () => {
        await enter();
        fireEvent.click(screen.getByRole("button", { name: "View projects" }));
        fireEvent.click(screen.getByRole("button", { name: "New project" }));
        const form = within(
            screen.getByRole("dialog", { name: "Create audit project" }),
        );
        fireEvent.change(form.getByLabelText("Project name"), {
            target: { value: "Privileged access" },
        });
        fireEvent.change(form.getByLabelText("Purchasing unit"), {
            target: { value: "Old unit" },
        });
        fireEvent.change(form.getByRole("combobox", { name: "Project type" }), {
            target: { value: "it" },
        });
        expect(form.queryByLabelText("Purchasing unit")).toBeNull();
        fireEvent.change(form.getByLabelText(/System name/), {
            target: { value: "Directory" },
        });
        fireEvent.change(form.getByRole("combobox", { name: "Exposure" }), {
            target: { value: "3" },
        });
        fireEvent.change(form.getByRole("combobox", { name: "Test cycle" }), {
            target: { value: "Retest" },
        });
        fireEvent.click(form.getByRole("button", { name: "Create project" }));
        await screen.findByText("Privileged access");
        const project = (await demoClient.workspace("m-alex")).projects[0];
        expect(project).toMatchObject({
            typeId: "it",
            rating: 3,
            round: "Retest",
        });
        expect(project.customFields).toEqual({ system: "Directory" });
    });
    it("focuses the project name and only creates a project on submit", async () => {
        await enter();
        fireEvent.click(screen.getByRole("button", { name: "View projects" }));
        const open = screen.getByRole("button", { name: "New project" });
        fireEvent.click(open);
        const name = screen.getByRole("textbox", { name: "Project name" });
        expect(document.activeElement).toBe(name);
        fireEvent.change(name, { target: { value: "Cancelled audit" } });
        fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
        expect(screen.queryByText("Cancelled audit")).toBeNull();

        fireEvent.click(open);
        fireEvent.change(
            screen.getByRole("textbox", { name: "Project name" }),
            {
                target: { value: "Warehouse audit" },
            },
        );
        fireEvent.click(screen.getByRole("button", { name: "Create project" }));
        await screen.findByText("Warehouse audit");
        expect(
            screen.queryByRole("textbox", { name: "Project name" }),
        ).toBeNull();
        expect(
            within(screen.getByRole("table")).getByText("Warehouse audit"),
        ).toBeTruthy();
    });

    it("keeps labelled navigation and the issue count when collapsed", async () => {
        await enter();
        const toggle = screen.getByRole("button", { name: "Collapse sidebar" });
        fireEvent.click(toggle);
        expect(toggle.getAttribute("aria-expanded")).toBe("false");
        fireEvent.click(screen.getByRole("button", { name: "Issues 3" }));
        expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
            "Issues",
        );
        fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
        expect(toggle.getAttribute("aria-expanded")).toBe("true");
    });

    it("dismisses the mobile drawer after selecting a destination", async () => {
        vi.stubGlobal("matchMedia", () => ({
            matches: true,
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
        }));
        await enter();
        const drawer = screen.getByRole<HTMLDialogElement>("dialog", {
            hidden: true,
        });
        // jsdom does not implement native modal dialog methods.
        drawer.showModal = () => {
            drawer.open = true;
        };
        drawer.close = () => {
            drawer.open = false;
        };
        const menu = screen.getByRole("button", { name: "Open navigation" });
        fireEvent.click(menu);
        expect(drawer.open).toBe(true);
        fireEvent.click(
            within(drawer).getByRole("button", { name: "Projects" }),
        );
        expect(drawer.open).toBe(false);
        expect(menu.getAttribute("aria-expanded")).toBe("false");
        expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
            "Projects",
        );
    });

    it("uses the current organization's membership for portfolio owners", async () => {
        await enter();
        fireEvent.change(screen.getByLabelText("Switch organization"), {
            target: { value: "org-northstar" },
        });
        expect(
            await screen.findByText(
                "No projects are visible in this workspace.",
            ),
        ).toBeTruthy();
        fireEvent.change(screen.getByLabelText("Choose active demo account"), {
            target: { value: "m-nora" },
        });
        await screen.findByText("Manufacturing Quality Review");
        const portfolio = within(screen.getByRole("table"));
        expect(
            portfolio.getByText("Manufacturing Quality Review"),
        ).toBeTruthy();
        expect(portfolio.getByText("Owen Brooks")).toBeTruthy();
        fireEvent.click(screen.getByRole("button", { name: "View projects" }));
        expect(
            within(screen.getByRole("table")).getByText("Owen Brooks"),
        ).toBeTruthy();
    });
});
