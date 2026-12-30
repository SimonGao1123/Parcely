import type { BuyerPurpose } from "@/types/checkout";
import type { StorefrontStyle } from "@/types/storefront";

// Mirrors ShippingAddressSerializer - where one payment or subscription ships.
export type ShippingAddress = {
    id: number;
    name: string;
    line1: string;
    line2: string;
    city: string;
    state: string;
    postal_code: string;
    country: string; // ISO alpha-2
    phone: string;
};

// Mirrors AddressSerializer - one entry in the buyer's address book at one seller.
export type Address = ShippingAddress & { is_default: boolean };

// What POST and PATCH take. PATCH wants the whole address too: an edit archives the
// old row and returns a new one with a new id.
export type AddressInput = Omit<Address, "id">;

// What every use of the address book needs, wherever it is shown.
export type AddressBookData = {
    storefrontSlug: string;
    purpose: BuyerPurpose;
    addresses: Address[];
    // Shown instead of the addresses, which are then empty without the buyer having none.
    loadError?: string;
    // The store's shipping_countries. Addresses are shared by all of a seller's stores,
    // so some may be ones this store doesn't ship to.
    countries: string[];
    style: StorefrontStyle;
};
