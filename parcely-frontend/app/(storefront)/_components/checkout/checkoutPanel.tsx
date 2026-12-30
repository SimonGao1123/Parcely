'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";
import { forgetBuyer } from "@/lib/api/checkout/forgetBuyer";
import { startCartCheckout, startSubscriptionCheckout } from "@/lib/api/checkout/startCheckout";
import type { AddressBookData } from "@/types/address";
import type { CheckoutBuyer } from "@/types/checkout";
import AddressBook from "../addresses/addressBook";
import EmailVerification from "./emailVerification";
import { PRIMARY_CLASS, PRIMARY_STYLE } from "./themedStyles";

export type CheckoutTarget = { kind: "cart" } | { kind: "subscription"; planId: number };

// The last steps before Stripe, for both flows: confirm who is paying and where it
// ships, then leave.
// Payment details are only ever entered on Stripe's own page.
export default function CheckoutPanel({
    storefrontSlug,
    target,
    buyer,
    signedInEmail,
    unavailable,
    book,
}: {
    storefrontSlug: string;
    target: CheckoutTarget;
    buyer: CheckoutBuyer | null;
    // Signed in, checkout must use the account's own address - the backend refuses
    // any other - so it is filled in and locked.
    signedInEmail: string | null;
    // Why checkout cannot start at all (sold out), shown in place of the button.
    unavailable?: string | null;
    // Null when the store doesn't ship, and then no address is asked for.
    book: AddressBookData | null;
}) {
    const [pending, startTransition] = useTransition();
    const [error, setError] = useState<string | null>(null);

    // The backend only answers for a token that fits who is signed in - the linked
    // account, or nobody for a guest - so a token left in the browser by someone
    // else comes back null and they verify as themselves.
    const verified = buyer !== null;

    const proceed = (addressId: number | null) =>
        startTransition(async () => {
            setError(null);
            // Navigates to Stripe on success, so returning at all means it didn't.
            const result =
                target.kind === "cart"
                    ? await startCartCheckout(storefrontSlug, addressId)
                    : await startSubscriptionCheckout(storefrontSlug, target.planId, addressId);
            setError(result.error);
        });

    if (!verified) {
        return (
            <section className="flex flex-col gap-3 rounded-lg border border-current/15 px-4 py-4">
                <div className="flex flex-col gap-0.5">
                    <h2 className="font-medium">Confirm your email</h2>
                    <p className="text-sm opacity-70">
                        We&apos;ll send a code to confirm it&apos;s you. Your receipt goes to this address.
                    </p>
                </div>
                {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
                <EmailVerification
                    storefrontSlug={storefrontSlug}
                    purpose="checkout"
                    defaultEmail={signedInEmail}
                    lockEmail={signedInEmail !== null}
                />
            </section>
        );
    }

    const payButton = (addressId: number | null) => (
        <Button
            variant="unstyled"
            onClick={() => proceed(addressId)}
            disabled={pending || (book !== null && addressId === null)}
            className={`${PRIMARY_CLASS} w-full`}
            style={PRIMARY_STYLE}
        >
            {pending ? "Opening secure checkout…" : "Continue to payment"}
        </Button>
    );

    return (
        <section className="flex flex-col gap-3 rounded-lg border border-current/15 px-4 py-4">
            <p className="text-sm">
                <span className="opacity-70">Checking out as </span>
                <span className="font-medium">{buyer.email}</span>
                {signedInEmail === null && (
                    <>
                        {" · "}
                        <Button
                            variant="unstyled"
                            onClick={() => startTransition(() => forgetBuyer(storefrontSlug, "checkout"))}
                            disabled={pending}
                            className="underline opacity-70 hover:opacity-100"
                        >
                            Not you?
                        </Button>
                    </>
                )}
            </p>

            {buyer.blocked ? (
                <p className="text-sm text-red-600">You can&apos;t purchase from this store.</p>
            ) : unavailable ? (
                <p className="text-sm opacity-70">{unavailable}</p>
            ) : book ? (
                <>
                    <h2 className="font-medium">Shipping address</h2>
                    <AddressBook {...book}>
                        {(selected) => payButton(selected?.id ?? null)}
                    </AddressBook>
                </>
            ) : (
                payButton(null)
            )}

            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
        </section>
    );
}
