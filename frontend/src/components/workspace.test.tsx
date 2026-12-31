// @vitest-environment jsdom
import {
    cleanup,
    fireEvent,
    render,
    screen,
    within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Workspace } from "./workspace";

beforeEach(() => {
    vi.stubGlobal("localStorage", { getItem: () => null, setItem: vi.fn() });
    // jsdom has no layout engine. Browser checks cover the chart dimensions.
    vi.stubGlobal(
        "ResizeObserver",
        class {
            observe() {}
            disconnect() {}
        },
    );
});

afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
});

describe("workspace navigation", () => {
    it("focuses the project name and only creates a project on submit", () => {
        render(<Workspace />);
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
        expect(
            screen.queryByRole("textbox", { name: "Project name" }),
        ).toBeNull();
        expect(
            within(screen.getByRole("table")).getByText("Warehouse audit"),
        ).toBeTruthy();
    });

    it("keeps labelled navigation and the issue count when collapsed", () => {
        render(<Workspace />);
        const toggle = screen.getByRole("button", { name: "Collapse sidebar" });
        fireEvent.click(toggle);
        expect(toggle.getAttribute("aria-expanded")).toBe("false");
        fireEvent.click(screen.getByRole("button", { name: "Issues (3)" }));
        expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
            "Issues",
        );
        fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
        expect(toggle.getAttribute("aria-expanded")).toBe("true");
    });

    it("dismisses the mobile drawer after selecting a destination", () => {
        vi.stubGlobal("matchMedia", () => ({
            matches: true,
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
        }));
        render(<Workspace />);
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

    it("uses the current organization's membership for portfolio owners", () => {
        render(<Workspace />);
        fireEvent.change(screen.getByLabelText("Switch organization"), {
            target: { value: "org-northstar" },
        });
        expect(
            screen.getByText("No projects are visible in this workspace."),
        ).toBeTruthy();
        fireEvent.change(screen.getByLabelText("Choose active demo account"), {
            target: { value: "m-nora" },
        });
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
