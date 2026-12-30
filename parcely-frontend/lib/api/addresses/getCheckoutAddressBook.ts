import type { AddressBookData } from "@/types/address";
import type { CheckoutBuyer } from "@/types/checkout";
import type { Storefront } from "@/types/storefront";
import { getAddresses } from "./getAddresses";

// What the checkout panel needs to ask for an address, or null if the store doesn't ship.
// Nothing is fetched until the buyer is verified, since until then nobody's addresses
// could be shown.
export async function getCheckoutAddressBook(
    storefront: Storefront,
    buyer: CheckoutBuyer | null,
): Promise<AddressBookData | null> {
    if (storefront.shipping_countries.length === 0) return null;
    const saved = buyer && !buyer.blocked ? await getAddresses(storefront.slug, "checkout") : null;
    return {
        storefrontSlug: storefront.slug,
        purpose: "checkout",
        ...(saved ?? { addresses: [] }),
        countries: storefront.shipping_countries,
        style: storefront.style,
    };
}
