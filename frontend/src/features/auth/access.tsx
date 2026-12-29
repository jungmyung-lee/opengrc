"use client";
import { ArrowRight, Building2, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Account } from "@/lib/api/client";
import { roleLabels } from "@/lib/domain";

export function AccessPanel({
    title,
    children,
    error,
}: {
    title: string;
    children: React.ReactNode;
    error?: string;
}) {
    return (
        <main className="access">
            <div className="access-panel">
                <div className="access-brand">
                    <span className="brand-mark" aria-hidden>
                        g
                    </span>{" "}
                    openGRC
                </div>
                <h1>{title}</h1>
                {error && (
                    <p className="form-error" role="alert">
                        {error}
                    </p>
                )}
                {children}
            </div>
        </main>
    );
}

export function Login({
    demo,
    busy,
    error,
    login,
}: {
    demo: boolean;
    busy: boolean;
    error?: string;
    login: (email: string, password: string) => void;
}) {
    return (
        <AccessPanel title="Sign in to your workspace" error={error}>
            <p>Use your account to access your audit work and assignments.</p>
            {demo && (
                <div className="demo-hint">
                    <b>Demo access</b>
                    <p>
                        Use the sample credentials below. Don’t enter a real
                        password.
                    </p>
                    <p>
                        For an admin preview, use{" "}
                        <strong>sam@kestrel.demo</strong> with the password{" "}
                        <strong>demo</strong>.
                    </p>
                </div>
            )}
            <form
                className="access-form"
                onSubmit={(e) => {
                    e.preventDefault();
                    const fields = new FormData(e.currentTarget);
                    login(
                        String(fields.get("email")).trim(),
                        String(fields.get("password")),
                    );
                }}
            >
                <label>
                    Email address
                    <Input
                        type="email"
                        name="email"
                        autoComplete="username"
                        required
                        defaultValue={demo ? "alex@kestrel.demo" : ""}
                    />
                </label>
                <label>
                    Password
                    <Input
                        type="password"
                        name="password"
                        autoComplete={demo ? "off" : "current-password"}
                        required
                        defaultValue={demo ? "demo" : ""}
                    />
                </label>
                <Button disabled={busy} type="submit">
                    {busy ? "Signing in…" : "Sign in"}
                    <ArrowRight />
                </Button>
            </form>
        </AccessPanel>
    );
}

export function OrganizationPicker({
    accounts,
    select,
    logout,
    error,
}: {
    accounts: Account[];
    select: (id: string) => void;
    logout: () => void;
    error?: string;
}) {
    return (
        <AccessPanel title="Choose an organization" error={error}>
            <p>
                Signed in as {accounts[0]?.name}. Your role depends on the
                organization you choose.
            </p>
            <div className="access-form">
                {accounts.map((a) => (
                    <button
                        className="account-option"
                        key={a.id}
                        onClick={() => select(a.id)}
                    >
                        <span className="org-icon">
                            <Building2 size={18} />
                        </span>
                        <span>
                            <b>{a.organization.name}</b>
                            <small>{roleLabels[a.role]}</small>
                        </span>
                        <ChevronRight size={18} />
                    </button>
                ))}
                <Button variant="outline" onClick={logout}>
                    Sign out
                </Button>
            </div>
        </AccessPanel>
    );
}
