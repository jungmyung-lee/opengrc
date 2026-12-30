"use client";

import { Check, Sparkles } from "lucide-react";
import { toast } from "sonner";
import type { DemoData, Id } from "@/lib/domain";
import { Status } from "@/components/ui/display";

export function AIPage({
    data,
    setData,
}: {
    data: DemoData;
    setData: React.Dispatch<React.SetStateAction<DemoData>>;
}) {
    const proposed = data.suggestions.filter((s) => s.state === "proposed");
    function decide(id: Id, state: "accepted" | "rejected") {
        setData((d) => ({
            ...d,
            suggestions: d.suggestions.map((s) =>
                s.id === id ? { ...s, state } : s,
            ),
        }));
        toast.success(`Suggestion ${state}`);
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
                                defaultValue={s.edited ?? s.original}
                                onBlur={(e) => {
                                    if (e.target.value !== s.original)
                                        setData((d) => ({
                                            ...d,
                                            suggestions: d.suggestions.map(
                                                (x) =>
                                                    x.id === s.id
                                                        ? {
                                                              ...x,
                                                              edited: e.target
                                                                  .value,
                                                          }
                                                        : x,
                                            ),
                                        }));
                                }}
                                aria-label="Human edited payload"
                            />
                        </div>
                    </div>
                    {s.state === "proposed" && (
                        <div className="suggestion-actions">
                            <span>
                                Original payload stays preserved when you edit.
                            </span>
                            <button
                                className="button secondary"
                                onClick={() => decide(s.id, "rejected")}
                            >
                                Reject
                            </button>
                            <button
                                className="button primary"
                                onClick={() => decide(s.id, "accepted")}
                            >
                                <Check size={14} /> Accept suggestion
                            </button>
                        </div>
                    )}
                </article>
            ))}
            {!proposed.length && (
                <div className="empty-state">
                    <Sparkles size={20} />
                    <h3>Review queue is clear</h3>
                    <p>Accepted and rejected suggestions remain in the log.</p>
                </div>
            )}
        </div>
    );
}
