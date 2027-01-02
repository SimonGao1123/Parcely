import type { MediaBlob } from "@/types/blob";
import type { PageSummary } from "@/types/page";
import type { FontFamily } from "@/types/style";
import type { PublicOwner } from "@/types/user";

// Seller-wide: set on the owner (Me.currency), so every storefront they own and
// every product under them is priced in it.
export type Currency = "usd" | "eur" | "cad";

export type Theme =
    | "minimalist"
    | "professional"
    | "artist"
    | "contemporary"
    | "timeless";

// Unlike PageBlockStyle every key is required — this is the base layer blocks
// inherit from, so there is nothing above it to fall back to.
export type StorefrontStyle = {
    background_color: string;
    font_family: FontFamily;
    font_scale: number;
    font_color: string;
    line_spacing: number;
};

// Mirrors StoreFrontSummarySerializer — no pages array.
export type StorefrontSummary = {
    id: number;
    title: string;
    description: string | null;
    slug: string;
    theme: Theme;
    style: StorefrontStyle;
    currency: Currency; // read-only, the owner's; changed through updateMe
    shipping_countries: string[]; // ISO alpha-2; empty means the store doesn't ship
    mailing_address?: string; // sent to the owner only
    logo_image: MediaBlob | null;
    banner_image: MediaBlob | null;
    owner: PublicOwner;
    homepage: PageSummary | null;
    created_at: string;
    updated_at: string;
    is_draft: boolean;
};

// Mirrors StoreFrontSerializer.
export type Storefront = StorefrontSummary & {
    pages: PageSummary[];
};
