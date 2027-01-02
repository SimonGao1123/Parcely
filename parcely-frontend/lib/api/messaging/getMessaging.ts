import { notFound } from "next/navigation";
import { apiFetch } from "../../api.server";
import { buyerHeaders } from "../checkout/buyerSession";
import { errorFrom } from "../formatErrors";
import type { Paginated } from "@/types/api";
import type { BuyerThread, Campaign, Conversation, SavedEmail, SellerThread } from "@/types/messaging";

// The seller's reads run beside requireStorefrontOwner, so a failure is a 404 for the
// reason getProducts gives: it must not win that race and turn a 404 into a 500.
async function owned<T>(storefrontSlug: string, path: string): Promise<T> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/emails/${path}`);
    if (!response.ok) notFound();
    return response.json();
}

export function getSavedEmails(storefrontSlug: string) {
    return owned<SavedEmail[]>(storefrontSlug, "saved/");
}

export function getSavedEmail(storefrontSlug: string, id: number) {
    return owned<SavedEmail>(storefrontSlug, `saved/${id}/`);
}

// One per plan at most, so all of them come at once.
export function getPurchaseEmails(storefrontSlug: string) {
    return owned<Campaign[]>(storefrontSlug, "campaigns/?kind=purchase");
}

export function getMassEmails(storefrontSlug: string, page: number) {
    return owned<Paginated<Campaign>>(storefrontSlug, `campaigns/?page=${page}`);
}

export function getConversations(storefrontSlug: string, page: number) {
    return owned<Paginated<Conversation>>(storefrontSlug, `conversations/?page=${page}`);
}

export function getSellerThread(storefrontSlug: string, customerId: number) {
    return owned<SellerThread>(storefrontSlug, `conversations/${customerId}/`);
}

// null means the buyer still has to prove who they are, as in getStorePurchases.
export async function getBuyerThread(
    storefrontSlug: string,
): Promise<BuyerThread | null | { error: string }> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/purchases/messages/`, {
        headers: await buyerHeaders(storefrontSlug, "purchases"),
    });
    if (response.status === 401 || response.status === 403) return null;
    if (!response.ok) return { error: await errorFrom(response, "Could not load your messages.") };
    return response.json();
}
