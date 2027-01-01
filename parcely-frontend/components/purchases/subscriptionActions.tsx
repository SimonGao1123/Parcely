'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";

type Action = () => Promise<{ error: string } | null>;

// Cancel, and for the buyer Resume and Update card, on one live subscription. The page supplies the
// actions already bound to it, so the buyer's pages and the seller's dashboard share this.
//
// Cancel is two presses, like removing a customer, and says what it will do first.
export default function SubscriptionActions({
    ending,
    endsOn,
    note,
    cancel,
    resume,
    updateCard,
}: {
    // Already cancelled and running out its time.
    ending: boolean;
    // When a cancel takes effect, formatted on the server so the browser's time zone can't
    // disagree with it. Null when it would end straight away.
    endsOn: string | null;
    // Anything else the viewer should know before confirming.
    note?: string;
    cancel: Action;
    // Left out for the seller, who must not restart charges on a buyer who cancelled.
    resume?: Action;
    // The buyer's too. Leaves for Stripe's page, so returning at all means it failed.
    updateCard?: Action;
}) {
    const [pending, startTransition] = useTransition();
    const [armed, setArmed] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const run = (action: Action) =>
        startTransition(async () => {
            setError(null);
            const result = await action();
            setArmed(false);
            if (result) setError(result.error);
        });

    if (ending && !resume) return null;

    const link = "self-start text-sm underline opacity-70 hover:opacity-100";

    return (
        <div className="flex flex-col gap-2">
            {/* Not once it is ending, when there is nothing left to pay. */}
            {updateCard && !ending && (
                <Button variant="unstyled" disabled={pending} onClick={() => run(updateCard)} className={link}>
                    Update card
                </Button>
            )}
            {ending && resume ? (
                <Button variant="unstyled" disabled={pending} onClick={() => run(resume)} className={link}>
                    {pending ? "Resuming…" : "Resume subscription"}
                </Button>
            ) : armed ? (
                <div className="flex flex-col gap-2 border-t border-current/10 pt-3 text-sm">
                    <p className="opacity-70">
                        {endsOn
                            ? `It stays active until ${endsOn}, then ends. No more payments will be taken.`
                            : "A payment is overdue, so it ends right away. No more payments will be taken."}
                        {note && ` ${note}`}
                    </p>
                    <div className="flex gap-4">
                        <Button
                            variant="unstyled"
                            disabled={pending}
                            onClick={() => run(cancel)}
                            className="font-medium text-red-700 underline"
                        >
                            {pending ? "Cancelling…" : "Confirm cancel"}
                        </Button>
                        <Button
                            variant="unstyled"
                            disabled={pending}
                            onClick={() => setArmed(false)}
                            className="underline opacity-70 hover:opacity-100"
                        >
                            Keep subscription
                        </Button>
                    </div>
                </div>
            ) : (
                <Button variant="unstyled" onClick={() => setArmed(true)} className={link}>
                    Cancel subscription
                </Button>
            )}
            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
        </div>
    );
}
