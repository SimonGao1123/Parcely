import type { ShippingAddress } from "@/types/address";
import type { MediaBlob } from "@/types/blob";
import type { BillingInterval } from "@/types/product";
import type { Currency } from "@/types/storefront";

type StorefrontName = { title: string; slug: string };

// Mirrors _StorefrontRefSerializer. The countries are what the store ships to now, which
// may no longer include where an old purchase went.
export type StorefrontRef = StorefrontName & { shipping_countries: string[] };

// Mirrors PurchasedStorefrontSerializer - one choice in the Purchases store filter.
export type PurchasedStorefront = StorefrontName & { logo_image: MediaBlob | null };

// Mirrors OrderLineSerializer - one billed line of a receipt.
export type OrderLine = {
    id: number;
    plan_name_snapshot: string;
    quantity: number;
    unit_price_cents: number;
};

// Mirrors PaymentSerializer - one movement of money. A Payment row only
// exists once money has moved, so all that can change after is how much went back.
export type Receipt = {
    id: number;
    created_at: string;
    amount_cents: number;
    refunded_cents: number;
    currency: Currency;
    card_brand: string | null;
    card_last4: string | null;
    kind: "one_time" | "subscription";
    storefront: StorefrontRef | null;
    orders: OrderLine[];
    shipping_address: ShippingAddress | null; // fixed when the payment was made
};

// Mirrors Stripe's subscription statuses verbatim.
export type SubscriptionStatus =
    | "active"
    | "trialing"
    | "past_due"
    | "unpaid"
    | "canceled"
    | "incomplete"
    | "incomplete_expired"
    | "paused";

// Mirrors SubscriptionSerializer. plan carries only what lib/price.ts formats.
export type PurchasedSubscription = {
    id: number;
    status: SubscriptionStatus;
    product_name: string;
    plan: {
        id: number;
        title: string | null;
        billing_interval: BillingInterval | null;
        billing_interval_count: number | null;
        trial_period_days: number | null;
    };
    unit_price_cents: number;
    currency: Currency;
    current_period_end: string | null;
    trial_end: string | null;
    cancel_at_period_end: boolean;
    ended_at: string | null;
    created_at: string;
    storefront: StorefrontRef;
    card_brand: string | null;
    card_last4: string | null;
    shipping_address: ShippingAddress | null; // where the next payment ships
};
