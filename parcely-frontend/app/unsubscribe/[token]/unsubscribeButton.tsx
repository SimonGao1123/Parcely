'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";
import { unsubscribe } from "@/lib/api/messaging/unsubscribe";

export default function UnsubscribeButton({
    token,
    email,
    unsubscribed,
}: {
    token: string;
    email: string;
    unsubscribed: boolean;
}) {
    const [done, setDone] = useState(unsubscribed);
    const [error, setError] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    if (done) {
        return <p className="text-sm">{email} won&apos;t get marketing emails from this seller anymore.</p>;
    }
    return (
        <>
            <p className="text-sm">
                Stop marketing emails from this seller to {email}? You&apos;ll still get emails about things you buy.
            </p>
            <Button
                disabled={pending}
                className="self-start"
                onClick={() =>
                    startTransition(async () => {
                        const result = await unsubscribe(token);
                        if (result) setError(result.error);
                        else setDone(true);
                    })
                }
            >
                Unsubscribe
            </Button>
            {error && <p className="text-sm text-red-600">{error}</p>}
        </>
    );
}
