"use client";
import { useEffect, useId, useRef } from "react";
import { X } from "lucide-react";

export function Modal({
    title,
    children,
    close,
}: {
    title: string;
    children: React.ReactNode;
    close: () => void;
}) {
    const ref = useRef<HTMLDialogElement>(null);
    const titleId = useId();
    useEffect(() => {
        const dialog = ref.current!;
        const trigger = document.activeElement;
        dialog.showModal();
        dialog.querySelector<HTMLElement>("[data-initial-focus]")?.focus();
        return () => {
            dialog.close();
            if (trigger instanceof HTMLElement) trigger.focus();
        };
    }, []);
    return (
        <dialog
            ref={ref}
            aria-labelledby={titleId}
            className="modal"
            onCancel={(e) => {
                e.preventDefault();
                close();
            }}
            onClick={(e) => {
                if (e.currentTarget === e.target) close();
            }}
        >
            <div className="modal-content">
                <button
                    type="button"
                    aria-label="Close"
                    className="modal-close"
                    onClick={close}
                >
                    <X size={17} />
                </button>
                <h2 id={titleId}>{title}</h2>
                {children}
            </div>
        </dialog>
    );
}
