'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";
import { changeSubscriptionAddress } from "@/lib/api/addresses/addressActions";
import type { AddressBookData } from "@/types/address";
import { PRIMARY_CLASS, PRIMARY_STYLE } from "../checkout/themedStyles";
import AddressBook from "./addressBook";

// Moves one live subscription to another address. Also how a subscription from before the
// store shipped gets its first one.
export default function SubscriptionAddress({
    subscriptionId,
    currentAddressId,
    book,
}: {
    subscriptionId: number;
    currentAddressId: number | null;
    book: AddressBookData;
}) {
    const [open, setOpen] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    if (!open) {
        return (
            <Button
                variant="unstyled"
                onClick={() => setOpen(true)}
                className="self-start text-sm underline opacity-70 hover:opacity-100"
            >
                {currentAddressId === null ? "Add shipping address" : "Change address"}
            </Button>
        );
    }

    const save = (addressId: number) =>
        startTransition(async () => {
            setError(null);
            const result = await changeSubscriptionAddress(book.storefrontSlug, subscriptionId, addressId);
            if (result) setError(result.error);
            else setOpen(false);
        });

    return (
        <div className="flex flex-col gap-3 border-t border-current/10 pt-3">
            <div className="flex items-start justify-between gap-4 text-sm">
                <p className="opacity-70">Applies from your next payment. Past orders keep their address.</p>
                <Button
                    variant="unstyled"
                    onClick={() => setOpen(false)}
                    disabled={pending}
                    className="shrink-0 underline opacity-70 hover:opacity-100"
                >
                    Close
                </Button>
            </div>
            <AddressBook {...book} initialId={currentAddressId ?? undefined}>
                {(selected) => (
                    <Button
                        variant="unstyled"
                        onClick={() => selected && save(selected.id)}
                        disabled={pending || selected === null || selected.id === currentAddressId}
                        className={`${PRIMARY_CLASS} self-start`}
                        style={PRIMARY_STYLE}
                    >
                        {pending ? "Saving…" : "Ship here"}
                    </Button>
                )}
            </AddressBook>
            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
        </div>
    );
}
