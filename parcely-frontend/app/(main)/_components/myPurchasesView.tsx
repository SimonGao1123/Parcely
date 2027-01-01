import Link from "next/link";
import { SignInButton } from "@clerk/nextjs";
import Button from "@/components/button";
import LinkTabs from "@/components/linkTabs";
import { cancelEndsOn, isLive } from "@/components/purchases/format";
import PurchaseList from "@/components/purchases/purchaseList";
import CardUpdatedNote from "@/components/purchases/cardUpdatedNote";
import SubscriptionActions from "@/components/purchases/subscriptionActions";
import UnsupportedAddress from "@/components/purchases/unsupportedAddress";
import { getMe } from "@/lib/api/auth/getMe";
import {
    getMyPurchases,
    getMyPurchaseStorefronts,
    type PurchaseKind,
} from "@/lib/api/purchases/getPurchases";
import { cancelMySubscription, resumeMySubscription, updateMyCard } from "@/lib/api/purchases/subscriptionActions";
import PurchaseStorefrontFilter from "./purchaseStorefrontFilter";

// Everything this account has bought, across every storefront. Signed in only:
// a guest purchase belongs to one store's seller, so a guest looks it up on that
// store's own Purchases page with an emailed code instead.
export default async function MyPurchasesView({
    kind,
    page,
    storefront,
    cardUpdated = false,
}: {
    kind: PurchaseKind;
    page: number;
    // Back from giving a new card on Stripe's page.
    cardUpdated?: boolean;
    // A storefront slug from ?storefront=, narrowing both tabs to that one store.
    storefront: string | null;
}) {
    const me = await getMe();

    return (
        <main className="mx-auto flex w-full max-w-2xl flex-col gap-5 px-6 py-10 text-stone-800">
            <h1 className="text-2xl font-semibold">Purchases</h1>
            {me && cardUpdated && <CardUpdatedNote />}
            {me ? <SignedIn kind={kind} page={page} storefront={storefront} /> : <SignedOut />}
        </main>
    );
}

function purchasesHref(kind: PurchaseKind, storefront: string | null, page = 1) {
    const params = new URLSearchParams();
    if (storefront) params.set("storefront", storefront);
    if (page > 1) params.set("page", String(page));
    const query = params.toString();
    return `/purchases/${kind}${query ? `?${query}` : ""}`;
}

async function SignedIn({
    kind,
    page,
    storefront,
}: {
    kind: PurchaseKind;
    page: number;
    storefront: string | null;
}) {
    const [data, storefronts] = await Promise.all([
        getMyPurchases(kind, page, storefront),
        getMyPurchaseStorefronts(),
    ]);

    return (
        <>
            <LinkTabs
                tabs={[
                    {
                        href: purchasesHref("subscriptions", storefront),
                        label: "Subscriptions",
                        active: kind === "subscriptions",
                    },
                    { href: purchasesHref("orders", storefront), label: "Orders", active: kind === "orders" },
                ]}
            />
            {/* One store has nothing to narrow to - unless the URL already names one,
                which still needs a way back to all of them. */}
            {(storefronts.length > 1 || storefront !== null) && (
                <PurchaseStorefrontFilter
                    storefronts={storefronts}
                    active={storefront}
                    // A new store starts from the first page.
                    hrefFor={(next) => purchasesHref(kind, next)}
                />
            )}
            <PurchaseList
                kind={kind}
                // null here means the Clerk session lapsed between getMe and this
                // read. Showing the empty state would claim they bought nothing.
                data={data ?? { error: "Your session expired. Sign in again." }}
                page={page}
                hrefFor={(next) => purchasesHref(kind, storefront, next)}
                showStorefront
                // Addresses are kept per seller, so they are changed on the store's own page -
                // which has nowhere to do it if the store doesn't ship.
                subscriptionAside={(sub) =>
                    isLive(sub) ? (
                        <>
                            {sub.storefront.shipping_countries.length > 0 && (
                                <>
                                    <UnsupportedAddress subscription={sub} />
                                    <Link
                                        href={`/${sub.storefront.slug}/purchases/subscriptions`}
                                        className="self-start text-sm underline opacity-70 hover:opacity-100"
                                    >
                                        {sub.shipping_address ? "Change address" : "Add shipping address"}
                                    </Link>
                                </>
                            )}
                            <SubscriptionActions
                                ending={sub.cancel_at_period_end}
                                endsOn={cancelEndsOn(sub)}
                                cancel={cancelMySubscription.bind(null, null, sub.id)}
                                resume={resumeMySubscription.bind(null, null, sub.id)}
                                updateCard={updateMyCard.bind(null, null, sub.id)}
                            />
                        </>
                    ) : null
                }
            />
        </>
    );
}

function SignedOut() {
    return (
        <section className="flex flex-col gap-3 rounded-lg border border-stone-300 bg-white px-5 py-4">
            <p className="text-sm text-stone-600">
                Sign in to see your subscriptions and orders from every store.
            </p>
            <SignInButton mode="modal">
                <Button className="self-start">Sign in</Button>
            </SignInButton>
            <p className="text-sm text-stone-500">
                Bought without an account? Open that store&apos;s Purchases page and confirm your
                email to see what you bought there.
            </p>
        </section>
    );
}
