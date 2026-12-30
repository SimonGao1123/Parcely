'use server'

import { refresh } from "next/cache";
import { apiFetch } from "../../api.server";
import { errorFrom } from "../formatErrors";

// Cancels one subscription and leaves the buyer otherwise alone. It runs to the end of
// what they paid for, unless a payment is overdue.
export async function cancelSubscription(
    storefrontSlug: string,
    subscriptionId: number,
): Promise<{ error: string } | null> {
    const response = await apiFetch(
        `/storefronts/${storefrontSlug}/dashboard/subscriptions/${subscriptionId}/cancel/`,
        { method: "POST" },
    );
    // On failure too: it can mean the subscription has already ended.
    refresh();
    if (!response.ok) return { error: await errorFrom(response, "Could not cancel this subscription.") };
    return null;
}

// Cancels the customer's subscriptions at Stripe, closes any checkout they have
// open and blocks them from checking out again, across every storefront the seller owns. History stays.
// Safe to repeat: a partial failure leaves the block in place, and a retry only
// touches what is left.
export async function removeCustomer(
    storefrontSlug: string,
    customerId: number,
): Promise<{ error: string } | null> {
    const response = await apiFetch(
        `/storefronts/${storefrontSlug}/dashboard/customers/${customerId}/remove/`,
        { method: "POST" },
    );
    // Refreshed either way: even a failure may have blocked them and cancelled some.
    refresh();
    if (!response.ok) return { error: await errorFrom(response, "Could not remove this customer.") };
    return null;
}

// Lets them buy again. Resubscribes no one.
export async function unblockCustomer(
    storefrontSlug: string,
    customerId: number,
): Promise<{ error: string } | null> {
    const response = await apiFetch(
        `/storefronts/${storefrontSlug}/dashboard/customers/${customerId}/unblock/`,
        { method: "POST" },
    );
    if (!response.ok) return { error: await errorFrom(response, "Could not unblock this customer.") };
    refresh();
    return null;
}
