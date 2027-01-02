'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";
import type { MessageInput } from "@/lib/api/messaging/messageActions";
import type { ActionResult, SavedEmail } from "@/types/messaging";
import EmailPicker from "./emailPicker";

const PLAIN_INPUT =
    "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-800 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none";

export default function MessageComposer({
    replyTo,
    send,
    inputClass = PLAIN_INPUT,
    button,
    saved,
}: {
    replyTo: string | null; // the last subject in the conversation
    send: (input: MessageInput) => Promise<ActionResult>;
    // A themed page passes its own look.
    inputClass?: string;
    button?: { className: string; style: React.CSSProperties };
    // Seller only: start from a saved email, and send in its design.
    saved?: { storefrontSlug: string; emails: SavedEmail[] };
}) {
    const reply = replyTo === null ? "" : /^re:/i.test(replyTo) ? replyTo : `Re: ${replyTo}`.slice(0, 200);
    const [subject, setSubject] = useState(reply);
    const [body, setBody] = useState("");
    const [design, setDesign] = useState<SavedEmail | null>(null);
    const [picking, setPicking] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    const submit = (event: React.FormEvent<HTMLFormElement>) => {
        event.preventDefault();
        startTransition(async () => {
            setError(null);
            const result = await send({
                subject: subject.trim(),
                body: body.trim(),
                ...(design ? { saved_email_id: design.id } : {}),
            });
            if (result) {
                setError(result.error);
                return;
            }
            setBody("");
            setDesign(null);
        });
    };

    return (
        <form onSubmit={submit} className="flex flex-col gap-3">
            {saved && (
                <div className="flex flex-col gap-2">
                    <div className="flex items-center gap-3 text-sm">
                        <Button variant="link" onClick={() => setPicking(!picking)}>
                            {picking ? "Hide saved emails" : "Use a saved email"}
                        </Button>
                        {design && (
                            <span className="text-stone-600">
                                Design: {design.name}{" "}
                                <Button variant="link" onClick={() => setDesign(null)}>
                                    Remove
                                </Button>
                            </span>
                        )}
                    </div>
                    {picking && (
                        <EmailPicker
                            emails={saved.emails}
                            storefrontSlug={saved.storefrontSlug}
                            value={design?.id ?? null}
                            onChange={(email) => {
                                setDesign(email);
                                setPicking(false);
                                // Never over something already typed.
                                if (!body.trim()) {
                                    setSubject(email.subject);
                                    setBody(email.body);
                                }
                            }}
                        />
                    )}
                </div>
            )}
            <input
                type="text"
                value={subject}
                maxLength={200}
                required
                aria-label="Subject"
                placeholder="Subject"
                onChange={(e) => setSubject(e.target.value)}
                className={inputClass}
            />
            <textarea
                value={body}
                rows={5}
                maxLength={20000}
                required
                aria-label="Message"
                placeholder="Write a message…"
                onChange={(e) => setBody(e.target.value)}
                className={inputClass}
            />
            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
            <Button
                type="submit"
                variant={button ? "unstyled" : "primary"}
                disabled={pending || !subject.trim() || !body.trim()}
                className={`self-start ${button?.className ?? ""}`}
                style={button?.style}
            >
                {pending ? "Sending…" : "Send"}
            </Button>
        </form>
    );
}
