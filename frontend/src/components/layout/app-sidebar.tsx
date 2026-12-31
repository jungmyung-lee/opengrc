"use client";
import { useEffect, useRef } from "react";
import {
    Building2,
    ChevronDown,
    ChevronsUpDown,
    LogOut,
    X,
} from "lucide-react";
import { roleLabels, type Membership, type Organization } from "@/lib/domain";
import { format } from "@/lib/format";
import type { nav, Page } from "./navigation";

interface SidebarProps {
    nav: typeof nav;
    mobileOpen: boolean;
    setMobileOpen: (open: boolean) => void;
    orgId: string;
    selectOrg: (id: string) => void;
    selectMember?: (id: string) => void;
    logout: () => void;
    organizations: Organization[];
    memberships: Membership[];
    member: Membership;
    page: Page;
    setPage: (page: Page) => void;
    issueCount: number;
}
export function AppSidebar({
    nav,
    mobileOpen,
    setMobileOpen,
    orgId,
    selectOrg,
    selectMember,
    logout,
    organizations,
    memberships,
    member,
    page,
    setPage,
    issueCount,
}: SidebarProps) {
    const groupedNav = [...new Set(nav.map((n) => n.group))];
    const role = member.role;
    const organizationName = organizations.find((o) => o.id === orgId)?.name;
    const drawer = useRef<HTMLDialogElement>(null);

    useEffect(() => {
        const dialog = drawer.current;
        if (!dialog) return;
        if (!mobileOpen) {
            if (dialog.open) dialog.close();
            return;
        }
        // A modal dialog keeps focus in the drawer and restores it on close.
        const compact = window.matchMedia("(max-width: 960px)");
        const dismiss = () => dialog.close();
        dialog.showModal();
        if (!compact.matches) dismiss();
        compact.addEventListener("change", dismiss);
        return () => compact.removeEventListener("change", dismiss);
    }, [mobileOpen]);

    const content = (
        <div className="sidebar-content">
            <div className="brand">
                <span className="brand-mark" aria-hidden="true">
                    g
                </span>
                <span className="brand-name">
                    open<span>GRC</span>
                </span>
                {mobileOpen && (
                    <button
                        type="button"
                        aria-label="Close navigation"
                        className="close-menu"
                        onClick={() => drawer.current?.close()}
                    >
                        <X size={21} />
                    </button>
                )}
            </div>
            <label className="org-control" title={organizationName}>
                <span className="org-icon">
                    <Building2 size={16} />
                </span>
                <span className="org-copy">
                    <small>Organization</small>
                    <b>{organizationName}</b>
                </span>
                <select
                    aria-label="Switch organization"
                    value={orgId}
                    disabled={organizations.length < 2}
                    onChange={(e) => {
                        selectOrg(e.target.value);
                        setMobileOpen(false);
                    }}
                >
                    {organizations.map((o) => (
                        <option key={o.id} value={o.id}>
                            {o.name}
                        </option>
                    ))}
                </select>
                {organizations.length > 1 && <ChevronDown size={16} />}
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
                                    aria-current={
                                        page === n.id ? "page" : undefined
                                    }
                                    title={
                                        n.id === "issues" && issueCount > 0
                                            ? `${n.label} ${issueCount}`
                                            : n.label
                                    }
                                    key={n.id}
                                    onClick={() => {
                                        setPage(n.id);
                                        setMobileOpen(false);
                                    }}
                                >
                                    <n.icon size={18} />
                                    <span className="nav-text">
                                        {n.label}
                                    </span>{" "}
                                    {n.id === "issues" && issueCount > 0 && (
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
                <label className="profile-select" title={member.name}>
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
                    {selectMember && (
                        <>
                            <ChevronsUpDown size={16} />
                            <select
                                aria-label="Choose active demo account"
                                value={member.id}
                                onChange={(e) => {
                                    selectMember(e.target.value);
                                    setMobileOpen(false);
                                }}
                            >
                                {memberships.map((m) => (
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
                        </>
                    )}
                </label>
                <button
                    className="sign-out"
                    aria-label="Sign out"
                    onClick={logout}
                >
                    <LogOut size={17} />
                    <span>Sign out</span>
                </button>
            </div>
        </div>
    );
    return (
        <>
            {!mobileOpen && (
                <aside
                    className="sidebar"
                    id="desktop-sidebar"
                    aria-label="Workspace"
                >
                    {content}
                </aside>
            )}
            <dialog
                className="sidebar-drawer"
                id="mobile-sidebar"
                aria-label="Workspace navigation"
                ref={drawer}
                onClose={() => setMobileOpen(false)}
                onClick={(event) => {
                    if (event.target === event.currentTarget)
                        event.currentTarget.close();
                }}
            >
                {mobileOpen && content}
            </dialog>
        </>
    );
}
