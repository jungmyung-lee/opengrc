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
