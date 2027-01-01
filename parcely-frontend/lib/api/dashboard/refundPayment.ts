'use server'

import { refresh } from "next/cache";
import { apiFetch } from "../../api.server";
import { errorFrom } from "../formatErrors";

// refundedCents is what the page showed as refunded already. The backend refuses if that is
// out of date, so repeating a refund that did go through can't send the money twice.
export async function refundPayment(
    storefrontSlug: string,
    paymentId: number,
    amountCents: number,
    refundedCents: number,
): Promise<{ error: string } | { pending: boolean }> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/dashboard/orders/${paymentId}/refund/`, {
        method: "POST",
        body: JSON.stringify({ amount_cents: amountCents, refunded_cents: refundedCents }),
    });
    // On failure too: it can mean the payment has changed since the page loaded.
    refresh();
    if (!response.ok) return { error: await errorFrom(response, "Could not refund this order. Try again.") };
    const { pending } = await response.json();
    return { pending };
}
