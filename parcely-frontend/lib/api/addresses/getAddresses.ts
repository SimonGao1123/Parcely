import { apiFetch } from "../../api.server";
import { buyerHeaders } from "../checkout/buyerSession";
import { errorFrom } from "../formatErrors";
import type { Address } from "@/types/address";
import type { BuyerPurpose } from "@/types/checkout";

// The buyer's saved addresses with this store's seller, default first. Null when there is
// nobody to answer for: a guest with no live code, or an account that has never checked
// out with this seller. Any other failure is reported rather than returned as no
// addresses, which would have them enter a "first" one that replaces their default.
export async function getAddresses(
    storefrontSlug: string,
    purpose: BuyerPurpose,
): Promise<{ addresses: Address[]; loadError?: string } | null> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/addresses/`, {
        headers: await buyerHeaders(storefrontSlug, purpose),
    });
    if (response.status === 401) return null;
    if (!response.ok) {
        return {
            addresses: [],
            loadError: await errorFrom(response, "Your addresses didn't load. Refresh and try again."),
        };
    }
    return { addresses: await response.json() };
}
