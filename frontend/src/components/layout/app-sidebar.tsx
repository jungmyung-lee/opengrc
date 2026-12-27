"use client";
import { Building2, ChevronDown, Sparkles } from "lucide-react";
import { roleLabels, type Membership, type Organization } from "@/lib/domain";
import { format } from "@/lib/format";
import { nav, type Page } from "./navigation";

interface SidebarProps {
    mobileOpen: boolean;
    setMobileOpen: (open: boolean) => void;
    orgId: string;
    selectOrg: (id: string) => void;
    selectMember: (id: string) => void;
    organizations: Organization[];
    memberships: Membership[];
    member: Membership;
    page: Page;
    setPage: (page: Page) => void;
    issueCount: number;
}
export function AppSidebar({
    mobileOpen,
    setMobileOpen,
    orgId,
    selectOrg,
    selectMember,
    organizations,
    memberships,
    member,
    page,
    setPage,
    issueCount,
}: SidebarProps) {
    const groupedNav = [...new Set(nav.map((n) => n.group))];
    const role = member.role;
    return (
        <>
            <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
                <div className="brand">
                    <span className="brand-mark">g</span>
                    <span>
                        open<span>GRC</span>
                    </span>
                </div>
                <label className="org-control">
                    <span className="org-icon">
                        <Building2 size={16} />
                    </span>
                    <span className="org-copy">
                        <small>DEMO ORGANIZATION</small>
                        <select
                            aria-label="Switch organization"
                            value={orgId}
                            onChange={(e) => selectOrg(e.target.value)}
                        >
                            {organizations.map((o) => (
                                <option key={o.id} value={o.id}>
                                    {o.name}
                                </option>
                            ))}
                        </select>
                    </span>
                    <ChevronDown size={14} />
                </label>
                <nav className="nav-scroll" aria-label="Main navigation">
                    {groupedNav.map((group) => (
                        <div className="nav-group" key={group}>
                            <p className="nav-label">{group}</p>
                            {nav
                                .filter((n) => n.group === group)
                                .map((n) => (
                                    <button
                                        className={`nav-item ${page === n.id ? "active" : ""}`}
                                        key={n.id}
                                        onClick={() => {
                                            setPage(n.id);
                                            setMobileOpen(false);
                                        }}
                                    >
                                        <n.icon size={17} />
                                        {n.label}
                                        {n.id === "issues" &&
                                            issueCount > 0 && (
                                                <span className="nav-count">
                                                    {issueCount}
                                                </span>
                                            )}
                                    </button>
                                ))}
                        </div>
                    ))}
                </nav>
                <div className="sidebar-bottom">
                    <div className="demo-note">
                        <Sparkles size={15} />
                        <span>
                            <b>Demo workspace</b>
                            <small>All records are synthetic</small>
                        </span>
                    </div>
                    <label className="profile-select">
                        <span className="avatar">
                            {member.name
                                .split(" ")
                                .map((x) => x[0])
                                .join("")}
                        </span>
                        <span className="profile-copy">
                            <b>{member.name}</b>
                            <small>{roleLabels[role]}</small>
                        </span>
                        <select
                            aria-label="Choose active demo account"
                            value={member.id}
                            onChange={(e) => selectMember(e.target.value)}
                        >
                            {memberships
                                .filter((m) => m.organizationId === orgId)
                                .map((m) => (
                                    <option
                                        disabled={m.status !== "ACTIVE"}
                                        key={m.id}
                                        value={m.id}
                                    >
                                        {m.name} · {roleLabels[m.role]}
                                        {m.status !== "ACTIVE"
                                            ? " · " + format(m.status)
                                            : ""}
                                    </option>
                                ))}
                        </select>
                    </label>
                </div>
            </aside>
            {mobileOpen && (
                <button
                    className="scrim"
                    onClick={() => setMobileOpen(false)}
                    aria-label="Close navigation"
                />
            )}
        </>
    );
}
