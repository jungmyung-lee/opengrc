"use client";

import { Check, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { useState } from "react";
import type { Change, WorkspaceData } from "@/lib/api/client";
import { errorText } from "@/lib/api/http";
import type { Suggestion } from "@/lib/domain";
import { Button } from "@/components/ui/button";
import { Status } from "@/components/ui/display";

export function AIPage({
    data,
    save,
}: {
    data: WorkspaceData;
    save: (command: Change) => Promise<void>;
}) {
    const proposed = data.suggestions.filter((s) =>
        data.reviewable.includes(s.id),
    );
    const [draft, setDraft] = useState<Record<string, string>>({});
    async function decide(s: Suggestion, state: Suggestion["state"]) {
        try {
            await save({
                kind: "suggestion",
                id: s.id,
                edited: draft[s.id] ?? s.edited,
                state,
            });
            if (state !== "proposed") toast.success(`Suggestion ${state}`);
        } catch (error) {
            toast.error(errorText(error));
        }
    }
    return (
        <div className="ai-layout">
            <section className="ai-intro">
                <span className="ai-orb">
                    <Sparkles size={21} />
                </span>
                <div>
                    <h2>AI suggestion review</h2>
                    <p>
                        Simulated output only. Review the original text and
                        record a human decision before use.
                    </p>
                </div>
                <span className="simulated-tag">SIMULATED</span>
            </section>
            {data.suggestions.map((s) => (
                <article className="panel suggestion-card" key={s.id}>
                    <div className="suggestion-head">
                        <div>
                            <span className="eyebrow">
                                {s.feature.replaceAll("_", " ").toUpperCase()}
                            </span>
                            <h3>Suggestion {s.id}</h3>
                        </div>
                        <Status value={s.state} />
                    </div>
                    <div className="suggestion-columns">
                        <div>
                            <label>Original AI payload · read only</label>
                            <pre>{s.original}</pre>
                        </div>
                        <div>
                            <label>Human edited payload</label>
                            <textarea
                                value={draft[s.id] ?? s.edited ?? s.original}
                                readOnly={!data.reviewable.includes(s.id)}
                                onChange={(event) =>
                                    setDraft({
                                        ...draft,
                                        [s.id]: event.target.value,
                                    })
                                }
                                onBlur={() => {
                                    if (
                                        data.reviewable.includes(s.id) &&
                                        draft[s.id] !== undefined &&
                                        draft[s.id] !== s.edited
                                    )
                                        void decide(s, "proposed");
                                }}
                                aria-label="Human edited payload"
                            />
                        </div>
                    </div>
                    {data.reviewable.includes(s.id) && (
                        <div className="suggestion-actions">
                            <span>
                                Original payload stays preserved when you edit.
                            </span>
                            <Button
                                variant="outline"
                                onClick={() => decide(s, "rejected")}
                            >
                                Reject
                            </Button>
                            <Button onClick={() => decide(s, "accepted")}>
                                <Check size={14} /> Accept suggestion
                            </Button>
                        </div>
                    )}
                </article>
            ))}
            {!proposed.length && (
                <div className="empty-state">
                    <Sparkles size={20} />
                    <h3>Review queue is clear</h3>
                    <p>There are no decisions waiting for you.</p>
                </div>
            )}
        </div>
    );
}
