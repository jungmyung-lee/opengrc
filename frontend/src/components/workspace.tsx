"use client";

import { useEffect, useMemo, useState } from "react";
import {
    Bell,
    BriefcaseBusiness,
    Menu,
    PanelLeftClose,
    PanelLeftOpen,
    Plus,
    RotateCcw,
    Search,
} from "lucide-react";
import { toast } from "sonner";
import type { Action } from "@/lib/domain";
import type { Account, Change, WorkspaceData } from "@/lib/api/client";
import { errorText } from "@/lib/api/http";
import { AppSidebar } from "@/components/layout/app-sidebar";
import { visibleNavigation, type Page } from "@/components/layout/navigation";
import { Button } from "@/components/ui/button";
import { ProjectForm } from "@/features/projects/project-form";
import { typeFor } from "@/lib/project-types";
import { format } from "@/lib/format";
import { Dashboard } from "@/features/dashboard/dashboard";
import { ProjectPage } from "@/features/projects/project-page";
import { IssuePage } from "@/features/issues/issue-page";
import { ActionPage } from "@/features/actions/action-page";
import { MembersPage } from "@/features/members/members-page";
import { AIPage } from "@/features/ai/ai-page";
import { HistoryPage } from "@/features/history/history-page";
import { SettingsPage } from "@/features/settings/settings-page";

export function Workspace({
    data,
    member,
    accounts,
    logout,
    select,
    preview,
    reset,
    save,
    problem,
}: {
    data: WorkspaceData;
    member: Account;
    accounts: Account[];
    logout: () => void;
    select: (id: string) => void;
    preview?: (id: string) => void;
    reset?: () => void;
    save: (command: Change) => Promise<void>;
    problem: string;
}) {
    const { organization, organizationId: orgId } = member;
    const [requestedPage, setPage] = useState<Page>("dashboard");
    const nav = visibleNavigation(data.allowed);
    const page = nav.some((n) => n.id === requestedPage)
        ? requestedPage
        : "dashboard";
    const portfolio = data.allowed.includes("view_projects");
    const [query, setQuery] = useState("");
    const [showNew, setShowNew] = useState(false);
    const [mobileOpen, setMobileOpen] = useState(false);
    const [collapsed, setCollapsed] = useState(false);
    useEffect(() => {
        document.scrollingElement?.scrollTo({ top: 0 });
    }, [page]);
    const canCreateProject = data.allowed.includes("create_projects");
    const {
        memberships: members,
        projects: visibleProjects,
        issues,
        actions,
        tests,
    } = data;
    const pageTitle = nav.find((n) => n.id === page)?.label ?? "Dashboard";
    const filteredProjects = visibleProjects.filter((p) =>
        `${p.name} ${typeFor(data.projectTypes, p)?.name ?? ""} ${p.status}`
            .toLowerCase()
            .includes(query.toLowerCase()),
    );
    const metrics = useMemo(
        () => ({
            active: visibleProjects.filter(
                (p) =>
                    p.status === "planning" ||
                    p.status === "fieldwork" ||
                    p.status === "reporting",
            ).length,
            closed: visibleProjects.filter((p) => p.status === "closed").length,
            submitted: tests.filter((t) => t.status === "submitted").length,
            open: issues.filter((i) => i.status !== "closed").length,
            high: issues.filter(
                (i) =>
                    ["high", "critical"].includes(i.rating?.tone ?? "") &&
                    i.status !== "closed",
            ).length,
            overdue: actions.filter(
                (a) =>
                    a.dueDate < "2026-06-04" &&
                    a.status !== "verified" &&
                    a.status !== "closed",
            ).length,
        }),
        [visibleProjects, tests, issues, actions],
    );
    async function updateAction(action: Action) {
        const next = data.transitions[action.id];
        if (!next) return;
        try {
            await save({ kind: "action", id: action.id, status: next });
            toast.success(`Action marked ${format(next).toLowerCase()}`);
        } catch (error) {
            toast.error(errorText(error));
        }
    }
    return (
        <div
            className={collapsed ? "app-shell sidebar-collapsed" : "app-shell"}
        >
            <a className="skip-link" href="#workspace-content">
                Skip to content
            </a>
            <AppSidebar
                nav={nav}
                mobileOpen={mobileOpen}
                setMobileOpen={setMobileOpen}
                orgId={orgId}
                selectOrg={(orgId) => {
                    const next = accounts.find(
                        (a) => a.organizationId === orgId,
                    );
                    if (next) select(next.id);
                }}
                selectMember={preview}
                logout={logout}
                organizations={accounts.map((a) => a.organization)}
                memberships={data.previewAccounts ?? members}
                member={member}
                page={page}
                setPage={setPage}
                issueCount={issues.length}
            />
            <section className="workspace">
                <header className="topbar">
                    <button
                        className="desktop-menu icon-btn"
                        aria-label={
                            collapsed ? "Expand sidebar" : "Collapse sidebar"
                        }
                        aria-expanded={!collapsed}
                        aria-controls="desktop-sidebar"
                        onClick={() => setCollapsed(!collapsed)}
                    >
                        {collapsed ? (
                            <PanelLeftOpen size={19} />
                        ) : (
                            <PanelLeftClose size={19} />
                        )}
                    </button>
                    <button
                        className="mobile-menu icon-btn"
                        onClick={() => setMobileOpen(true)}
                        aria-label="Open navigation"
                        aria-controls="mobile-sidebar"
                        aria-expanded={mobileOpen}
                        aria-haspopup="dialog"
                    >
                        <Menu size={22} />
                    </button>
                    <div className="breadcrumbs">
                        Workspace <span>/</span>
                        <b>{pageTitle}</b>
                    </div>
                    <b className="mobile-brand">openGRC</b>
                    <div className="top-actions">
                        {portfolio && (
                            <label className="global-search">
                                <Search size={15} />
                                <input
                                    value={query}
                                    onChange={(e) => {
                                        setQuery(e.target.value);
                                        setPage("projects");
                                    }}
                                    placeholder="Search projects"
                                    aria-label="Search projects"
                                />
                            </label>
                        )}
                        <button
                            className="icon-btn"
                            title="Notifications"
                            onClick={() =>
                                toast("You are all caught up in the demo.")
                            }
                        >
                            <Bell size={17} />
                            <i />
                        </button>
                    </div>
                </header>
                {problem && (
                    <p className="form-error" role="alert">
                        {problem}
                    </p>
                )}
                {reset && (
                    <div className="demo-banner">
                        <span className="pulse" />
                        <b>Demo workspace</b>
                        <span>
                            Synthetic data · Changes stay in this browser
                        </span>
                        <button onClick={reset}>
                            <RotateCcw size={13} /> Reset demo data
                        </button>
                    </div>
                )}
                <main
                    className="page-wrap"
                    tabIndex={-1}
                    id="workspace-content"
                >
                    <div className="page-heading">
                        <div>
                            <div className="eyebrow">
                                {organization.name.toUpperCase()} <span>·</span>{" "}
                                AUDIT WORKSPACE
                            </div>
                            <h1>
                                {page === "dashboard"
                                    ? `Good morning, ${member.name.split(" ")[0]}`
                                    : pageTitle}
                            </h1>
                            <p className="page-subtitle">
                                {page === "dashboard"
                                    ? !portfolio
                                        ? "Your remediation work and next steps."
                                        : "Here’s what is moving across your audit portfolio."
                                    : page === "projects"
                                      ? "Plan and track audit work across your organization."
                                      : page === "actions"
                                        ? "Track remediation commitments, owners, and due dates."
                                        : "Review connected records in your synthetic audit workspace."}
                            </p>
                        </div>
                        <div className="heading-actions">
                            {page === "projects" && canCreateProject && (
                                <Button onClick={() => setShowNew(true)}>
                                    <Plus size={16} /> New project
                                </Button>
                            )}
                            {page === "dashboard" && portfolio && (
                                <Button onClick={() => setPage("projects")}>
                                    <BriefcaseBusiness size={15} /> View
                                    projects
                                </Button>
                            )}
                        </div>
                    </div>
                    {page === "dashboard" && (
                        <Dashboard
                            access={data}
                            onUpdate={updateAction}
                            metrics={metrics}
                            setPage={setPage}
                        />
                    )}
                    {page === "projects" && (
                        <ProjectPage
                            teams={data.teams}
                            save={save}
                            types={data.projectTypes}
                            projects={filteredProjects}
                            members={members}
                            query={query}
                            setQuery={setQuery}
                            onNew={
                                canCreateProject
                                    ? () => setShowNew(true)
                                    : undefined
                            }
                        />
                    )}
                    {page === "issues" && (
                        <IssuePage
                            issues={issues}
                            projects={visibleProjects}
                            members={members}
                        />
                    )}
                    {page === "actions" && (
                        <ActionPage
                            transitions={data.transitions}
                            actions={actions}
                            issues={issues}
                            members={members}
                            onUpdate={updateAction}
                        />
                    )}
                    {page === "members" && (
                        <MembersPage members={members} save={save} />
                    )}
                    {page === "ai" && <AIPage data={data} save={save} />}
                    {page === "history" && <HistoryPage data={data} />}
                    {page === "settings" && (
                        <SettingsPage org={organization} onReset={reset} />
                    )}
                    {reset && (
                        <footer className="page-foot">
                            <span>
                                openGRC <b>·</b> Synthetic frontend
                                demonstration
                            </span>
                            <span>
                                Frontend role previews are not security
                                controls.
                            </span>
                        </footer>
                    )}
                </main>
            </section>
            {showNew && canCreateProject && (
                <ProjectForm
                    types={data.projectTypes}
                    organization={organization.name}
                    close={() => setShowNew(false)}
                    create={async (project) => {
                        await save({ kind: "create", project });
                        setShowNew(false);
                        setQuery("");
                        setPage("projects");
                        toast.success("Project created");
                    }}
                />
            )}
        </div>
    );
}
