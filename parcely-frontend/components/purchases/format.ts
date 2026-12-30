import { formatPrice, planIntervalPhrase } from "@/lib/price";
import type { PurchasedSubscription } from "@/types/purchases";

// Pinned for the same reason lib/price.ts pins its locale. These render on the
// server only, so there is no hydration to disagree with, but one format everywhere.
const DATE = new Intl.DateTimeFormat("en-US", { dateStyle: "medium" });

export function formatDate(iso: string): string {
    return DATE.format(new Date(iso));
}

const BRANDS: Record<string, string> = {
    amex: "Amex",
    diners: "Diners Club",
    discover: "Discover",
    jcb: "JCB",
    link: "Link",
    mastercard: "Mastercard",
    unionpay: "UnionPay",
    visa: "Visa",
};

// "Visa •••• 4242", or just "Link" for a payment made without giving us a card. Null when
// nothing is known - a $0 trial, or a lookup that failed when the payment was recorded.
export function cardLabel(brand: string | null, last4: string | null): string | null {
    if (!brand && !last4) return null;
    const name = brand
        ? (BRANDS[brand] ?? (brand[0].toUpperCase() + brand.slice(1)).replaceAll("_", " "))
        : "Card";
    return last4 ? `${name} •••• ${last4}` : name;
}

export function subscriptionPrice(sub: PurchasedSubscription): string {
    const price = formatPrice(sub.unit_price_cents, sub.currency);
    const phrase = planIntervalPhrase({ ...sub.plan, price_cents: sub.unit_price_cents });
    return phrase ? `${price} ${phrase}` : price;
}

// The one date that matters for where this subscription stands right now.
export function subscriptionTimeline(sub: PurchasedSubscription): string | null {
    switch (sub.status) {
        case "canceled":
        case "incomplete_expired":
            return sub.ended_at ? `Ended ${formatDate(sub.ended_at)}` : "Ended";
        case "past_due":
        case "unpaid":
            return "Payment overdue — update your card to keep it";
        case "trialing":
            if (!sub.trial_end) return "Free trial";
            return sub.cancel_at_period_end
                ? `Trial ends ${formatDate(sub.trial_end)}, then it ends`
                : `Trial ends ${formatDate(sub.trial_end)}`;
        default:
            if (!sub.current_period_end) return null;
            return sub.cancel_at_period_end
                ? `Ends ${formatDate(sub.current_period_end)}`
                : `Renews ${formatDate(sub.current_period_end)}`;
    }
}

// Mirrors LIVE_SUBSCRIPTION_STATUSES in billing/models.py.
export function isLive(sub: PurchasedSubscription): boolean {
    return ["active", "trialing", "past_due", "unpaid"].includes(sub.status);
}

// When cancelling a live subscription would take effect, or null if that is right away.
// Mirrors cancel() in billing/subscription_actions.py.
export function cancelEndsOn(sub: PurchasedSubscription): string | null {
    if (sub.status !== "active" && sub.status !== "trialing") return null;
    const end = sub.status === "trialing" ? sub.trial_end : sub.current_period_end;
    return end ? formatDate(end) : "the end of the current period";
}

// What is wrong with where a live subscription ships, or null. Nothing stops it renewing
// either way, so whoever is looking has to be told. A store that ships nowhere has no
// countries to be outside of, and no address the buyer could change to.
export function shippingIssue(sub: PurchasedSubscription): "missing" | "unsupported" | null {
    const countries = sub.storefront.shipping_countries;
    if (countries.length === 0 || !isLive(sub)) return null;
    if (!sub.shipping_address) return "missing";
    return countries.includes(sub.shipping_address.country) ? null : "unsupported";
}

const STATUS: Record<PurchasedSubscription["status"], { label: string; tone: "good" | "warn" | "muted" }> = {
    active: { label: "Active", tone: "good" },
    trialing: { label: "Trial", tone: "good" },
    past_due: { label: "Past due", tone: "warn" },
    unpaid: { label: "Unpaid", tone: "warn" },
    incomplete: { label: "Incomplete", tone: "warn" },
    paused: { label: "Paused", tone: "muted" },
    canceled: { label: "Ended", tone: "muted" },
    incomplete_expired: { label: "Expired", tone: "muted" },
};

export function subscriptionStatus(sub: PurchasedSubscription) {
    return STATUS[sub.status];
}
