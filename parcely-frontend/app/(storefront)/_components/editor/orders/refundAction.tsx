'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";
import { refundPayment } from "@/lib/api/dashboard/refundPayment";
import { formatPrice } from "@/lib/price";
import type { SellerReceipt } from "@/types/dashboard";

// Send some or all of a payment back. Opening the form is the first press and confirming is
// the second, since a refund can't be undone.
export default function RefundAction({
    storefrontSlug,
    receipt,
}: {
    storefrontSlug: string;
    receipt: SellerReceipt;
}) {
    const [pending, startTransition] = useTransition();
    const [open, setOpen] = useState(false);
    const [amount, setAmount] = useState("");
    const [message, setMessage] = useState<{ text: string; bad: boolean } | null>(null);

    const left = receipt.amount_cents - receipt.refunded_cents;
    // Every currency a store can use has two decimals.
    const cents = /^\d+(\.\d{1,2})?$/.test(amount.trim()) ? Math.round(Number(amount) * 100) : 0;
    const valid = cents > 0 && cents <= left;

    const confirm = () =>
        startTransition(async () => {
            setMessage(null);
            const result = await refundPayment(storefrontSlug, receipt.id, cents, receipt.refunded_cents);
            setOpen(false);
            if ("error" in result) setMessage({ text: result.error, bad: true });
            else if (result.pending) {
                setMessage({
                    text: "Your Stripe balance is too low right now. Stripe will send this refund once it covers it.",
                    bad: false,
                });
            }
        });

    return (
        <div className="flex flex-col gap-2 text-sm">
            {open ? (
                <div className="flex flex-col gap-2 border-t border-stone-200 pt-3">
                    <label className="flex items-center gap-2">
                        Amount ({receipt.currency.toUpperCase()})
                        <input
                            inputMode="decimal"
                            value={amount}
                            disabled={pending}
                            onChange={(event) => setAmount(event.target.value)}
                            className="w-28 rounded-lg border border-stone-300 bg-white px-3 py-1.5 focus:border-stone-500 focus:outline-none"
                        />
                        <span className="text-stone-500">of {formatPrice(left, receipt.currency)}</span>
                    </label>
                    <p className="text-stone-600">
                        This comes out of your Stripe balance and can&apos;t be undone. Stripe keeps its
                        original fee.
                        {receipt.kind === "subscription" &&
                            " It doesn't cancel the subscription. Do that from the Subscriptions tab."}
                    </p>
                    <div className="flex gap-4">
                        <Button
                            variant="unstyled"
                            disabled={pending || !valid}
                            onClick={confirm}
                            className="font-medium text-red-700 underline"
                        >
                            {pending ? "Refunding…" : valid ? `Refund ${formatPrice(cents, receipt.currency)}` : "Refund"}
                        </Button>
                        <Button variant="link" disabled={pending} onClick={() => setOpen(false)}>
                            Keep
                        </Button>
                    </div>
                </div>
            ) : (
                left > 0 && (
                    <Button
                        variant="link"
                        className="self-start"
                        onClick={() => {
                            setAmount((left / 100).toFixed(2));
                            setMessage(null);
                            setOpen(true);
                        }}
                    >
                        Refund
                    </Button>
                )
            )}
            {message && <p className={message.bad ? "text-red-600" : "text-amber-700"}>{message.text}</p>}
        </div>
    );
}
