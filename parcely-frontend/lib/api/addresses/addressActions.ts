'use server'

import { refresh } from "next/cache";
import { apiFetch } from "../../api.server";
import { buyerHeaders, clearBuyerCookie } from "../checkout/buyerSession";
import { errorFrom } from "../formatErrors";
import type { Address, AddressInput } from "@/types/address";
import type { BuyerPurpose } from "@/types/checkout";

type Failure = { error: string };

async function call(
    storefrontSlug: string,
    purpose: BuyerPurpose,
    path: string,
    method: "POST" | "PATCH" | "DELETE",
    body?: object,
): Promise<Response | Failure> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/${path}`, {
        method,
        ...(body ? { body: JSON.stringify(body) } : {}),
        headers: await buyerHeaders(storefrontSlug, purpose),
    });

    if (response.status === 401) {
        // The code lapsed while the page was open. Dropping the cookie brings the
        // verification step back.
        await clearBuyerCookie(storefrontSlug, purpose);
        refresh();
        return { error: "Your verification expired. Confirm your email again." };
    }

    // On failure too: it can mean the page is out of date, such as an address removed in
    // another tab.
    refresh();
    if (!response.ok) return { error: await errorFrom(response, "Could not save. Try again.") };
    return response;
}

// Without an id, a new address. With one, an edit - which comes back under a new id,
// because the old version is kept for the orders already sent to it.
export async function saveAddress(
    storefrontSlug: string,
    purpose: BuyerPurpose,
    input: AddressInput,
    id?: number,
): Promise<{ address: Address } | Failure> {
    const result = await call(
        storefrontSlug,
        purpose,
        id === undefined ? "addresses/" : `addresses/${id}/`,
        id === undefined ? "POST" : "PATCH",
        input,
    );
    return "error" in result ? result : { address: await result.json() };
}

export async function removeAddress(
    storefrontSlug: string,
    purpose: BuyerPurpose,
    id: number,
): Promise<Failure | null> {
    const result = await call(storefrontSlug, purpose, `addresses/${id}/`, "DELETE");
    return "error" in result ? result : null;
}

export async function makeDefaultAddress(
    storefrontSlug: string,
    purpose: BuyerPurpose,
    id: number,
): Promise<Failure | null> {
    const result = await call(storefrontSlug, purpose, `addresses/${id}/default/`, "POST");
    return "error" in result ? result : null;
}

// From the next payment on. Payments already made keep the address they had.
export async function changeSubscriptionAddress(
    storefrontSlug: string,
    subscriptionId: number,
    addressId: number,
): Promise<Failure | null> {
    const result = await call(
        storefrontSlug,
        "purchases",
        `purchases/subscriptions/${subscriptionId}/address/`,
        "PATCH",
        { address_id: addressId },
    );
    return "error" in result ? result : null;
}
