import {
    Activity,
    FolderKanban,
    LayoutDashboard,
    ListChecks,
    Settings,
    ShieldAlert,
    Sparkles,
    Users,
} from "lucide-react";

export type Page =
    | "dashboard"
    | "projects"
    | "issues"
    | "actions"
    | "members"
    | "ai"
    | "history"
    | "settings";
export const nav: {
    id: Page;
    label: string;
    icon: typeof LayoutDashboard;
    group: string;
}[] = [
    {
        id: "dashboard",
        label: "Dashboard",
        icon: LayoutDashboard,
        group: "Workspace",
    },
    {
        id: "projects",
        label: "Projects",
        icon: FolderKanban,
        group: "Workspace",
    },
    {
        id: "issues",
        label: "Issues",
        icon: ShieldAlert,
        group: "Audit operations",
    },
    {
        id: "actions",
        label: "Remediation actions",
        icon: ListChecks,
        group: "Audit operations",
    },
    {
        id: "ai",
        label: "AI review queue",
        icon: Sparkles,
        group: "AI assistance",
    },
    { id: "members", label: "Members", icon: Users, group: "Administration" },
    {
        id: "history",
        label: "Audit history",
        icon: Activity,
        group: "Administration",
    },
    {
        id: "settings",
        label: "Settings",
        icon: Settings,
        group: "Administration",
    },
];

import type { Permission } from "@/lib/api/client";
export function visibleNavigation(allowed: Permission[]) {
    const required: Record<Page, Permission | null> = {
        dashboard: null,
        issues: null,
        actions: null,
        projects: "view_projects",
        ai: "view_ai_run_log",
        members: "manage_memberships",
        history: "view_change_history",
        settings: "manage_organization_settings",
    };
    return nav.filter((link) => {
        const permission = required[link.id];
        return permission === null || allowed.includes(permission);
    });
}
