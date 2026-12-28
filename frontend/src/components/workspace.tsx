"use client";

import { useEffect, useMemo, useState } from "react";
import {
    Bell,
    BriefcaseBusiness,
    FolderKanban,
    Menu,
    PanelLeftClose,
    PanelLeftOpen,
    Plus,
    RotateCcw,
    Search,
    X,
} from "lucide-react";
import { toast } from "sonner";
import {
    Action,
    DemoData,
    Project,
    Role,
    roleLabels,
    seed,
} from "@/lib/domain";
import { readDemo, resetDemo, writeDemo } from "@/lib/mock-store";
import { AppSidebar } from "@/components/layout/app-sidebar";
import { nav, type Page } from "@/components/layout/navigation";
import { format } from "@/lib/format";
import { Dashboard } from "@/features/dashboard/dashboard";
import { ProjectPage } from "@/features/projects/project-page";
import { IssuePage } from "@/features/issues/issue-page";
import { ActionPage } from "@/features/actions/action-page";
import { MembersPage } from "@/features/members/members-page";
import { AIPage } from "@/features/ai/ai-page";
import { HistoryPage } from "@/features/history/history-page";
import { SettingsPage } from "@/features/settings/settings-page";

export function Workspace() {
    const [data, setData] = useState<DemoData>(seed);
    const [ready, setReady] = useState(false);
    const [orgId, setOrgId] = useState("org-kestrel");
    const [memberId, setMemberId] = useState("m-alex");
    const [page, setPage] = useState<Page>("dashboard");
    const [query, setQuery] = useState("");
    const [showNew, setShowNew] = useState(false);
    const [mobileOpen, setMobileOpen] = useState(false);
    const [collapsed, setCollapsed] = useState(false);
    const [projectName, setProjectName] = useState("");
    const [projectType, setProjectType] = useState("Procurement audit");
    useEffect(() => {
        document.scrollingElement?.scrollTo({ top: 0 });
    }, [page]);
    useEffect(() => {
        // Local storage is only available after hydration; the initial render uses the seed.
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setData(readDemo());
        setReady(true);
        const org = localStorage.getItem("opengrc-org");
        const mem = localStorage.getItem("opengrc-member");
        if (org) setOrgId(org);
        if (mem) setMemberId(mem);
    }, []);
    useEffect(() => {
        if (ready) writeDemo(data);
    }, [data, ready]);
    const organization =
        data.organizations.find((x) => x.id === orgId) ?? data.organizations[0];
    const member =
        data.memberships.find(
            (x) => x.id === memberId && x.organizationId === orgId,
        ) ??
        data.memberships.find(
            (x) => x.organizationId === orgId && x.status === "ACTIVE",
        )!;
    const role: Role = member.role;
    const canCreateProject = role !== "viewer" && role !== "business_user";
    const members = data.memberships.filter((m) => m.organizationId === orgId);
    const projects = data.projects.filter((p) => p.organizationId === orgId);
    const visibleProjects =
        role === "admin"
            ? projects
            : projects.filter(
                  (p) => p.ownerId === member.id || role === "business_user",
              );
    const projectIds = new Set(visibleProjects.map((p) => p.id));
    const issues = data.issues.filter((i) => projectIds.has(i.projectId));
    const actions =
        role === "business_user"
            ? data.actions.filter((a) => a.ownerId === member.id)
            : data.actions.filter((a) =>
                  issues.some((i) => i.id === a.issueId),
              );
    const tests = data.tests.filter((t) => projectIds.has(t.projectId));
    const pageTitle = nav.find((n) => n.id === page)?.label ?? "Dashboard";
    const filteredProjects = visibleProjects.filter((p) =>
        `${p.name} ${p.type} ${p.status}`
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
            high: issues.filter((i) => i.severity >= 3 && i.status !== "closed")
                .length,
            overdue: actions.filter(
                (a) =>
                    a.dueDate < "2026-06-04" &&
                    a.status !== "verified" &&
                    a.status !== "closed",
            ).length,
        }),
        [visibleProjects, tests, issues, actions],
    );
    function selectOrg(id: string) {
        setOrgId(id);
        localStorage.setItem("opengrc-org", id);
        const next = data.memberships.find(
            (m) => m.organizationId === id && m.status === "ACTIVE",
        );
        if (next) {
            setMemberId(next.id);
            localStorage.setItem("opengrc-member", next.id);
        }
        setPage("dashboard");
        setQuery("");
        toast.success("Organization context switched");
    }
    function selectMember(id: string) {
        const m = data.memberships.find((x) => x.id === id);
        if (!m || m.status !== "ACTIVE")
            return toast.error(
                "Only ACTIVE memberships can enter the demo workspace",
            );
        setMemberId(id);
        localStorage.setItem("opengrc-member", id);
        setQuery("");
        toast.success(`Demo role: ${roleLabels[m.role]}`);
    }
    function createProject(e: React.FormEvent) {
        e.preventDefault();
        if (!projectName.trim()) return;
        const project: Project = {
            id: `p-${crypto.randomUUID()}`,
            organizationId: orgId,
            type: projectType,
            name: projectName.trim(),
            status: "planning",
            start: "2026-06-01",
            end: "2026-09-30",
            ownerId: member.id,
            progress: 0,
        };
        setData((d) => ({ ...d, projects: [project, ...d.projects] }));
        setProjectName("");
        setShowNew(false);
        setPage("projects");
        toast.success("Project created in demo data");
    }
    function updateAction(action: Action) {
        const sequence: Action["status"][] = [
            "open",
            "submitted",
            "verified",
            "closed",
        ];
        const next =
            sequence[(sequence.indexOf(action.status) + 1) % sequence.length];
        setData((d) => ({
            ...d,
            actions: d.actions.map((a) =>
                a.id === action.id ? { ...a, status: next } : a,
            ),
        }));
        toast.success(`Action marked ${format(next).toLowerCase()}`);
    }
    function reset() {
        resetDemo();
        setData(seed);
        setOrgId("org-kestrel");
        setMemberId("m-alex");
        localStorage.setItem("opengrc-org", "org-kestrel");
        localStorage.setItem("opengrc-member", "m-alex");
        toast.success("Demo data reset");
    }

    return (
        <div
            className={collapsed ? "app-shell sidebar-collapsed" : "app-shell"}
        >
            <a className="skip-link" href="#workspace-content">
                Skip to content
            </a>
            <AppSidebar
                mobileOpen={mobileOpen}
                setMobileOpen={setMobileOpen}
                orgId={orgId}
                selectOrg={selectOrg}
                selectMember={selectMember}
                organizations={data.organizations}
                memberships={members}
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
                <div className="demo-banner">
                    <span className="pulse" />
                    <b>Demo workspace</b>
                    <span>Synthetic data · Changes stay in this browser</span>
                    <button onClick={reset}>
                        <RotateCcw size={13} /> Reset demo data
                    </button>
                </div>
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
                                    ? role === "business_user"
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
                                <button
                                    className="button primary"
                                    onClick={() => setShowNew(true)}
                                >
                                    <Plus size={16} /> New project
                                </button>
                            )}
                            {page === "dashboard" &&
                                role !== "business_user" && (
                                    <button
                                        className="button primary"
                                        onClick={() => setPage("projects")}
                                    >
                                        <BriefcaseBusiness size={15} /> View
                                        projects
                                    </button>
                                )}
                        </div>
                    </div>
                    {page === "dashboard" && (
                        <Dashboard
                            role={role}
                            members={members}
                            projects={visibleProjects}
                            issues={issues}
                            actions={actions}
                            metrics={metrics}
                            setPage={setPage}
                        />
                    )}
                    {page === "projects" && (
                        <ProjectPage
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
                            actions={actions}
                            issues={issues}
                            members={members}
                            onUpdate={updateAction}
                        />
                    )}
                    {page === "members" && (
                        <MembersPage members={members} role={role} />
                    )}
                    {page === "ai" && <AIPage data={data} setData={setData} />}
                    {page === "history" && <HistoryPage />}
                    {page === "settings" && (
                        <SettingsPage org={organization} onReset={reset} />
                    )}
                    <footer className="page-foot">
                        <span>
                            openGRC <b>·</b> Synthetic frontend demonstration
                        </span>
                        <span>
                            Frontend role previews are not security controls.
                        </span>
                    </footer>
                </main>
            </section>
            {showNew && (
                <div
                    className="modal-backdrop"
                    role="presentation"
                    onMouseDown={(e) => {
                        if (e.target === e.currentTarget) setShowNew(false);
                    }}
                >
                    <form
                        className="modal"
                        onSubmit={createProject}
                        aria-labelledby="new-project-title"
                    >
                        <button
                            type="button"
                            className="modal-close"
                            onClick={() => setShowNew(false)}
                            aria-label="Close"
                        >
                            <X size={17} />
                        </button>
                        <span className="modal-icon">
                            <FolderKanban size={19} />
                        </span>
                        <h2 id="new-project-title">Create audit project</h2>
                        <p>Start a synthetic project in {organization.name}.</p>
                        <label>
                            Project name
                            <input
                                required
                                autoFocus
                                value={projectName}
                                onChange={(e) => setProjectName(e.target.value)}
                                placeholder="e.g. FY26 Vendor Review"
                            />
                        </label>
                        <label>
                            Project type
                            <select
                                value={projectType}
                                onChange={(e) => setProjectType(e.target.value)}
                            >
                                <option>Procurement audit</option>
                                <option>Financial audit</option>
                                <option>IT audit</option>
                                <option>Vendor audit</option>
                                <option>Operations audit</option>
                            </select>
                        </label>
                        <div className="modal-actions">
                            <button
                                type="button"
                                className="button secondary"
                                onClick={() => setShowNew(false)}
                            >
                                Cancel
                            </button>
                            <button className="button primary" type="submit">
                                <Plus size={15} /> Create project
                            </button>
                        </div>
                    </form>
                </div>
            )}
        </div>
    );
}
