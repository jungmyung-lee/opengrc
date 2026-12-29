"use client";

import {
    AlertCircle,
    ArrowRight,
    Check,
    ClipboardCheck,
    FolderKanban,
    Gauge,
    ListChecks,
    ShieldAlert,
} from "lucide-react";
import {
    Area,
    AreaChart,
    CartesianGrid,
    Cell,
    Pie,
    PieChart,
    ResponsiveContainer,
    Tooltip,
    XAxis,
    YAxis,
} from "recharts";
import { typeFor, type ProjectType } from "@/lib/project-types";
import { toast } from "sonner";
import type { Action, DemoData, Project, Role } from "@/lib/domain";
import type { Page } from "@/components/layout/navigation";
import { format, shortDate } from "@/lib/format";
import { Status, ActivityRow } from "@/components/ui/display";
import { ActionPage } from "@/features/actions/action-page";

export function Dashboard({
    role,
    members,
    projects,
    types,
    issues,
    actions,
    metrics,
    setPage,
}: {
    role: Role;
    members: DemoData["memberships"];
    projects: Project[];
    types: ProjectType[];
    issues: DemoData["issues"];
    actions: Action[];
    metrics: {
        active: number;
        closed: number;
        submitted: number;
        open: number;
        high: number;
        overdue: number;
    };
    setPage: (p: Page) => void;
}) {
    if (role === "business_user")
        return (
            <div className="dashboard">
                <div className="stats-grid">
                    {stat(
                        "My open actions",
                        actions.filter(
                            (a) =>
                                a.status === "open" || a.status === "rejected",
                        ).length,
                        "Assigned remediation work",
                        "indigo",
                        ListChecks,
                    )}
                    {stat(
                        "Awaiting review",
                        actions.filter((a) => a.status === "submitted").length,
                        "Submitted by you",
                        "blue",
                        ClipboardCheck,
                    )}
                    {stat(
                        "Verified",
                        actions.filter((a) => a.status === "verified").length,
                        "Completed actions",
                        "green",
                        Check,
                    )}
                    {stat(
                        "Due soon",
                        actions.filter(
                            (a) =>
                                a.dueDate <= "2026-06-18" &&
                                a.status !== "verified",
                        ).length,
                        "Upcoming commitment",
                        "amber",
                        AlertCircle,
                    )}
                </div>
                <ActionPage
                    actions={actions}
                    issues={issues}
                    members={members}
                    onUpdate={() =>
                        toast(
                            "Open the action to update its remediation status.",
                        )
                    }
                />
            </div>
        );
    const colors = {
        low: "#85b8a7",
        medium: "#e8bd68",
        high: "#e47c75",
        critical: "#b93237",
    };
    const counts = new Map<
        string,
        { name: string; color: string; value: number }
    >();
    for (const issue of issues) {
        const name = issue.rating?.label ?? "Unrated";
        const group = counts.get(name) ?? {
            name,
            color: issue.rating ? colors[issue.rating.tone] : "#8695ac",
            value: 0,
        };
        group.value += 1;
        counts.set(name, group);
    }
    const pie = [...counts.values()];
    const trend = [
        { name: "Jan", plan: 22, actual: 18 },
        { name: "Feb", plan: 34, actual: 31 },
        { name: "Mar", plan: 48, actual: 43 },
        { name: "Apr", plan: 62, actual: 55 },
        { name: "May", plan: 75, actual: 68 },
        { name: "Jun", plan: 90, actual: 79 },
    ];
    return (
        <div className="dashboard">
            <div className="stats-grid">
                {stat(
                    "Total projects",
                    projects.length,
                    "In your current workspace",
                    "indigo",
                    FolderKanban,
                )}
                {stat(
                    "Active audits",
                    metrics.active,
                    `${metrics.closed} completed`,
                    "blue",
                    Gauge,
                )}
                {stat(
                    "Tests for review",
                    metrics.submitted,
                    "Ready for independent review",
                    "amber",
                    ClipboardCheck,
                )}
                {stat(
                    "Open issues",
                    metrics.open,
                    `${metrics.high} high severity`,
                    "rose",
                    ShieldAlert,
                )}
            </div>
            <div className="chart-grid">
                <section className="panel chart-panel">
                    <div className="panel-heading">
                        <div>
                            <h2>Audit progress</h2>
                            <p>Planned and completed milestones · 2026</p>
                        </div>
                        <span className="chart-legend">
                            <i /> Planned <i /> Complete
                        </span>
                    </div>
                    <div
                        className="chart-box"
                        role="img"
                        aria-label={`2026 audit milestones. ${trend.map((m) => `${m.name} ${m.plan} planned, ${m.actual} complete`).join(". ")}`}
                    >
                        <ResponsiveContainer width="100%" height="100%">
                            <AreaChart
                                data={trend}
                                margin={{
                                    top: 10,
                                    right: 8,
                                    left: -22,
                                    bottom: 0,
                                }}
                            >
                                <defs>
                                    <linearGradient
                                        id="actualFill"
                                        x1="0"
                                        y1="0"
                                        x2="0"
                                        y2="1"
                                    >
                                        <stop
                                            offset="0%"
                                            stopColor="#6a5de2"
                                            stopOpacity={0.2}
                                        />
                                        <stop
                                            offset="95%"
                                            stopColor="#6a5de2"
                                            stopOpacity={0}
                                        />
                                    </linearGradient>
                                </defs>
                                <CartesianGrid
                                    stroke="#edf0f4"
                                    vertical={false}
                                />
                                <XAxis
                                    dataKey="name"
                                    tickLine={false}
                                    axisLine={false}
                                    tick={{ fontSize: 11, fill: "#66758b" }}
                                />
                                <YAxis
                                    tickLine={false}
                                    axisLine={false}
                                    tick={{ fontSize: 11, fill: "#66758b" }}
                                />
                                <Tooltip />
                                <Area
                                    type="monotone"
                                    dataKey="plan"
                                    isAnimationActive={false}
                                    name="Planned"
                                    stroke="#a5a3dc"
                                    strokeDasharray="4 4"
                                    fill="none"
                                    strokeWidth={2}
                                />
                                <Area
                                    type="monotone"
                                    dataKey="actual"
                                    isAnimationActive={false}
                                    name="Complete"
                                    dot={{
                                        r: 3,
                                        fill: "white",
                                        strokeWidth: 2,
                                    }}
                                    stroke="#6255d9"
                                    fill="url(#actualFill)"
                                    strokeWidth={2.4}
                                />
                            </AreaChart>
                        </ResponsiveContainer>
                    </div>
                </section>
                <section className="panel chart-panel">
                    <div className="panel-heading">
                        <div>
                            <h2>Issue severity</h2>
                            <p>Findings by rating</p>
                        </div>
                        <button
                            className="text-link"
                            onClick={() => setPage("issues")}
                        >
                            Issue register <ArrowRight size={14} />
                        </button>
                    </div>
                    <div className="severity-body">
                        <div className="pie-box">
                            <ResponsiveContainer width="100%" height="100%">
                                <PieChart>
                                    <Pie
                                        data={pie}
                                        dataKey="value"
                                        isAnimationActive={false}
                                        innerRadius={51}
                                        outerRadius={74}
                                        paddingAngle={3}
                                    >
                                        {pie.map((x) => (
                                            <Cell key={x.name} fill={x.color} />
                                        ))}
                                    </Pie>
                                    <Tooltip />
                                </PieChart>
                            </ResponsiveContainer>
                            <div className="pie-center">
                                <b>{issues.length}</b>
                                <small>
                                    {issues.length === 1 ? "issue" : "issues"}
                                </small>
                            </div>
                        </div>
                        <div className="severity-legend">
                            {pie.map((x) => (
                                <div key={x.name}>
                                    <i style={{ background: x.color }} />
                                    <span>{x.name}</span>
                                    <b>{x.value}</b>
                                </div>
                            ))}
                        </div>
                    </div>
                </section>
            </div>
            <div className="content-grid">
                <section className="panel portfolio-panel">
                    <div className="panel-heading">
                        <div>
                            <h2>Audit portfolio</h2>
                            <p>Progress across your current projects</p>
                        </div>
                        <button
                            className="text-link"
                            onClick={() => setPage("projects")}
                        >
                            All projects <ArrowRight size={14} />
                        </button>
                    </div>
                    {projects.length === 0 ? (
                        <p className="empty-inline">
                            No projects are visible in this workspace.
                        </p>
                    ) : (
                        <div className="table-scroll">
                            <table>
                                <thead>
                                    <tr>
                                        <th>PROJECT</th>
                                        <th>OWNER</th>
                                        <th>STATUS</th>
                                        <th>PROGRESS</th>
                                        <th>END DATE</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {projects.slice(0, 5).map((p) => (
                                        <tr key={p.id}>
                                            <td className="portfolio-project">
                                                <b className="project-name">
                                                    {p.name}
                                                </b>
                                                <small className="cell-sub">
                                                    {typeFor(types, p)?.name ??
                                                        "Configuration unavailable"}
                                                </small>
                                            </td>
                                            <td className="portfolio-owner">
                                                <span className="compact-label">
                                                    Owner{" "}
                                                </span>
                                                {members.find(
                                                    (m) => m.id === p.ownerId,
                                                )?.name ?? "Unassigned"}
                                            </td>
                                            <td className="portfolio-status">
                                                <Status value={p.status} />
                                            </td>
                                            <td className="portfolio-progress">
                                                <div className="progress-cell">
                                                    <div className="progress-track">
                                                        <i
                                                            style={{
                                                                width: `${p.progress}%`,
                                                            }}
                                                        />
                                                    </div>
                                                    <small>{p.progress}%</small>
                                                </div>
                                            </td>
                                            <td className="portfolio-end">
                                                <span className="compact-label">
                                                    Ends{" "}
                                                </span>
                                                {shortDate(p.end)}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                    <div className="table-footer">
                        Showing {Math.min(projects.length, 5)} of{" "}
                        {projects.length} projects
                        <button onClick={() => setPage("projects")}>
                            Open portfolio <ArrowRight size={13} />
                        </button>
                    </div>
                </section>
                <section className="panel">
                    <div className="panel-heading">
                        <div>
                            <h2>Remediation actions</h2>
                            <p>Work across your projects</p>
                        </div>
                        <button
                            className="round-arrow"
                            onClick={() => setPage("actions")}
                            aria-label="View actions"
                        >
                            <ArrowRight size={15} />
                        </button>
                    </div>
                    <div className="work-list">
                        {actions.slice(0, 3).map((a) => (
                            <button
                                key={a.id}
                                className="work-item"
                                onClick={() => setPage("actions")}
                            >
                                <span className="work-icon">
                                    <ListChecks size={15} />
                                </span>
                                <span className="work-copy">
                                    <b>{a.title}</b>
                                    <small>
                                        Due {shortDate(a.dueDate)} ·{" "}
                                        {format(a.status)}
                                    </small>
                                </span>
                                <ArrowRight size={14} />
                            </button>
                        ))}
                        {!actions.length && (
                            <p className="empty-inline">No assigned actions</p>
                        )}
                    </div>
                </section>
            </div>
            <section className="panel activity-panel">
                <div className="panel-heading">
                    <div>
                        <h2>Recent activity</h2>
                        <p>Latest updates across your projects</p>
                    </div>
                    <button
                        className="text-link"
                        onClick={() => setPage("history")}
                    >
                        History <ArrowRight size={14} />
                    </button>
                </div>
                <div className="activity-list">
                    <ActivityRow
                        initials="JL"
                        name="Jordan Lee"
                        text="submitted a control test"
                        meta="Procurement review · 24 min ago"
                        tone="blue"
                    />
                    <ActivityRow
                        initials="RP"
                        name="Riley Park"
                        text="submitted remediation evidence"
                        meta="Payables review · 1 hr ago"
                        tone="green"
                    />
                    <ActivityRow
                        initials="SK"
                        name="Sam Kim"
                        text="updated project scope"
                        meta="Access review · 3 hrs ago"
                        tone="amber"
                    />
                </div>
            </section>
        </div>
    );
}
function stat(
    label: string,
    value: number,
    foot: string,
    tone: string,
    Icon: typeof Gauge,
) {
    return (
        <article className="stat-card">
            <div className="stat-top">
                <span>{label}</span>
                <span className={`stat-icon ${tone}`}>
                    <Icon size={16} />
                </span>
            </div>
            <strong>{value}</strong>
            <div className="stat-foot">{foot}</div>
        </article>
    );
}
