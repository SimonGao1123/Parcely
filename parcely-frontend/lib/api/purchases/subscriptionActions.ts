'use server'

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { apiFetch } from "../../api.server";
import { buyerHeaders, clearBuyerCookie } from "../checkout/buyerSession";
import { errorFrom } from "../formatErrors";

type Failure = { error: string };

// With a slug, one store's page, where a guest's emailed code is enough. Without one, the
// signed-in page across every store, which also reaches stores that went back to draft.
async function act(
    storefrontSlug: string | null,
    subscriptionId: number,
    action: "cancel" | "resume" | "card",
): Promise<Response | Failure> {
    const path = `purchases/subscriptions/${subscriptionId}/${action}/`;
    const response =
        storefrontSlug === null
            ? await apiFetch(`/billing/${path}`, { method: "POST" })
            : await apiFetch(`/storefronts/${storefrontSlug}/${path}`, {
                  method: "POST",
                  headers: await buyerHeaders(storefrontSlug, "purchases"),
              });

    if (response.status === 401 && storefrontSlug !== null) {
        // The code lapsed while the page was open. Dropping the cookie brings the
        // verification step back.
        await clearBuyerCookie(storefrontSlug, "purchases");
        refresh();
        return { error: "Your verification expired. Confirm your email again." };
    }

    // On failure too: it can mean the subscription has ended since the page loaded.
    refresh();
    if (!response.ok) return { error: await errorFrom(response, "Could not do that. Try again.") };
    return response;
}

// Ends when the paid period or trial does, or right away if a payment is overdue.
export async function cancelMySubscription(storefrontSlug: string | null, subscriptionId: number) {
    const result = await act(storefrontSlug, subscriptionId, "cancel");
    return "error" in result ? result : null;
}

// Undoes a cancel that hasn't taken effect yet. Nothing is charged until it next renews.
export async function resumeMySubscription(storefrontSlug: string | null, subscriptionId: number) {
    const result = await act(storefrontSlug, subscriptionId, "resume");
    return "error" in result ? result : null;
}

// Leaves for Stripe's page, where the card is entered. An overdue payment is tried again as
// soon as it is saved.
export async function updateMyCard(storefrontSlug: string | null, subscriptionId: number) {
    const result = await act(storefrontSlug, subscriptionId, "card");
    if ("error" in result) return result;
    const { url } = await result.json();
    redirect(url);
}
