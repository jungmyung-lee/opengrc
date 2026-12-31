"use client";
import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { Client, Session, Account, Change } from "@/lib/api/client";
import { ApiError, errorText } from "@/lib/api/http";
import { Button } from "@/components/ui/button";
import { Workspace } from "@/components/workspace";
import { AccessPanel, Login, OrganizationPicker } from "./access";

const sessionKey = ["session"] as const;
const expired = (error: unknown) =>
    error instanceof ApiError && error.status === 401;

export function SessionGate({ client = api }: { client?: Client }) {
    const cache = useQueryClient();
    const router = useRouter();
    const path = usePathname();
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState("");
    const session = useQuery({
        queryKey: sessionKey,
        queryFn: ({ signal }) => client.session(signal),
        retry: false,
        refetchOnWindowFocus: "always",
        refetchInterval: 60_000,
    });
    const accounts =
        session.data?.accounts.filter((a) => a.status === "ACTIVE") ?? [];
    const account = accounts.find((a) => a.id === session.data?.activeId);
    const destination =
        session.isPending || (session.error && !expired(session.error))
            ? null
            : !session.data || session.error
              ? "/login"
              : account
                ? "/"
                : "/organizations";
    useEffect(() => {
        if (destination && path !== destination) router.replace(destination);
    }, [router, destination, path]);
    useEffect(() => {
        if (!account || session.error)
            cache.removeQueries({ queryKey: ["workspace"] });
    }, [cache, account, session.error]);

    function replaceSession(next: Session | null) {
        toast.dismiss();
        cache.removeQueries({ queryKey: ["workspace"] });
        cache.getMutationCache().clear();
        cache.setQueryData(sessionKey, next);
    }
    async function transition(work: () => Promise<Session | null>) {
        if (busy) return;
        setBusy(true);
        setProblem("");
        try {
            await cache.cancelQueries({ queryKey: sessionKey });
            replaceSession(await work());
        } catch (error) {
            if (expired(error)) replaceSession(null);
            setProblem(errorText(error));
        } finally {
            setBusy(false);
        }
    }
    const logout = () =>
        transition(async () => {
            await client.logout();
            return null;
        });
    const select = (id: string) => transition(() => client.selectAccount(id));
    if (session.isPending || (busy && session.data))
        return (
            <p role="status" className="loading-message">
                Checking access…
            </p>
        );
    if (
        (session.error && !expired(session.error)) ||
        (session.data && !accounts.length)
    ) {
        return (
            <AccessPanel
                title="Workspace unavailable"
                error={
                    problem ||
                    (session.error
                        ? errorText(session.error)
                        : "No active memberships.")
                }
            >
                <div className="access-form">
                    <Button onClick={() => session.refetch()}>Retry</Button>
                    <Button variant="outline" onClick={logout}>
                        Sign out
                    </Button>
                </div>
            </AccessPanel>
        );
    }
    if (!session.data || session.error)
        return (
            <Login
                demo={!!client.demo}
                busy={busy}
                error={
                    problem || (session.error ? errorText(session.error) : "")
                }
                login={(email, password) =>
                    transition(() => client.login({ email, password }))
                }
            />
        );
    if (!account)
        return (
            <OrganizationPicker
                accounts={accounts}
                select={select}
                logout={logout}
                error={problem}
            />
        );
    return (
        <ActiveWorkspace
            key={account.id + ":" + account.role}
            account={account}
            client={client}
            accounts={accounts}
            logout={logout}
            select={select}
            transition={transition}
            problem={problem}
            onExpiry={() => {
                replaceSession(null);
                setProblem(new ApiError(401).message);
            }}
        />
    );
}

function ActiveWorkspace({
    client,
    account,
    accounts,
    logout,
    select,
    transition,
    problem,
    onExpiry,
}: {
    client: Client;
    account: Account;
    accounts: Account[];
    logout: () => void;
    select: (id: string) => void;
    transition: (work: () => Promise<Session | null>) => void;
    problem: string;
    onExpiry: () => void;
}) {
    const cache = useQueryClient();
    const query = useQuery({
        queryKey: ["workspace", account.id, account.role],
        gcTime: 0,
        queryFn: ({ signal }) => client.workspace(account.id, signal),
        retry: false,
        refetchOnWindowFocus: "always",
    });
    useEffect(() => {
        if (expired(query.error)) onExpiry();
    }, [query.error, onExpiry]);
    async function save(command: Change) {
        try {
            await client.change(account.id, command);
            if (
                cache.getQueryData<Session>(sessionKey)?.activeId !== account.id
            )
                return;
            if (command.kind === "membership" && command.id === account.id) {
                await cache.invalidateQueries({ queryKey: sessionKey });
            } else await query.refetch();
        } catch (error) {
            if (
                cache.getQueryData<Session>(sessionKey)?.activeId !== account.id
            )
                throw error;
            if (expired(error)) onExpiry();
            else if (error instanceof ApiError && error.status === 403)
                await query.refetch();
            throw error;
        }
    }
    if (query.isPending)
        return (
            <p role="status" className="loading-message">
                Loading workspace and projects…
            </p>
        );
    if (query.isError)
        return (
            <AccessPanel
                title="Unable to load workspace"
                error={errorText(query.error)}
            >
                <div className="access-form">
                    <Button onClick={() => query.refetch()}>Retry</Button>
                    <Button variant="outline" onClick={logout}>
                        Sign out
                    </Button>
                </div>
            </AccessPanel>
        );
    const demo = client.demo;
    return (
        <Workspace
            data={query.data}
            member={account}
            accounts={accounts}
            logout={logout}
            select={select}
            save={save}
            problem={problem}
            preview={
                demo ? (id) => transition(() => demo.preview(id)) : undefined
            }
            reset={demo ? () => transition(() => demo.reset()) : undefined}
        />
    );
}
