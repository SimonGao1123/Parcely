import { notFound } from "next/navigation";
import { SignInButton } from "@clerk/nextjs";
import AddressBook from "@/app/(storefront)/_components/addresses/addressBook";
import SubscriptionAddress from "@/app/(storefront)/_components/addresses/subscriptionAddress";
import EmailVerification from "@/app/(storefront)/_components/checkout/emailVerification";
import { INPUT_CLASS, PRIMARY_CLASS, PRIMARY_STYLE } from "@/app/(storefront)/_components/checkout/themedStyles";
import Button from "@/components/button";
import LinkTabs from "@/components/linkTabs";
import { cancelEndsOn, isLive } from "@/components/purchases/format";
import MessageComposer from "@/components/messaging/messageComposer";
import MessageThread from "@/components/messaging/messageThread";
import PurchaseList from "@/components/purchases/purchaseList";
import CardUpdatedNote from "@/components/purchases/cardUpdatedNote";
import SubscriptionActions from "@/components/purchases/subscriptionActions";
import UnsupportedAddress from "@/components/purchases/unsupportedAddress";
import { getAddresses } from "@/lib/api/addresses/getAddresses";
import { getBuyerThread } from "@/lib/api/messaging/getMessaging";
import { messageSeller } from "@/lib/api/messaging/messageActions";
import { getMe } from "@/lib/api/auth/getMe";
import { getStorePurchases, type PurchaseKind } from "@/lib/api/purchases/getPurchases";
import { cancelMySubscription, resumeMySubscription, updateMyCard } from "@/lib/api/purchases/subscriptionActions";
import { getStorefrontDetails } from "@/lib/api/storefront/getStorefrontDetails";
import type { AddressBookData } from "@/types/address";
import type { BuyerThread } from "@/types/messaging";
import type { Storefront } from "@/types/storefront";
import SignOutPurchasesButton from "./signOutPurchasesButton";

// What a buyer has bought from this one store, and where it ships. Signed in, their account answers;
// a guest proves their email with a code first, since a guest purchase has no
// account to sign into. Rendered by each subtab page, which knows which it is.
export default async function StorePurchasesView({
    storefrontSlug,
    kind,
    page,
    cardUpdated = false,
}: {
    storefrontSlug: string;
    kind: PurchaseKind | "addresses" | "messages";
    page: number;
    // Back from giving a new card on Stripe's page.
    cardUpdated?: boolean;
}) {
    const [storefront, me, data, thread] = await Promise.all([
        getStorefrontDetails(storefrontSlug),
        getMe(),
        kind === "addresses" || kind === "messages" ? null : getStorePurchases(storefrontSlug, kind, page),
        kind === "messages" ? getBuyerThread(storefrontSlug) : null,
    ]);

    // Nothing can have been bought from a draft.
    if (storefront.is_draft) notFound();

    const ships = storefront.shipping_countries.length > 0;
    if (kind === "addresses" && !ships) notFound();

    const saved =
        ships && (kind === "addresses" || (kind === "subscriptions" && data !== null))
            ? await getAddresses(storefrontSlug, "purchases")
            : null;
    const book: AddressBookData | null = saved && {
        storefrontSlug,
        purpose: "purchases",
        ...saved,
        countries: storefront.shipping_countries,
        style: storefront.style,
    };

    // Signed in is always enough. An account that has never checked out here simply has no
    // addresses yet, and a code would not change that.
    const verified =
        kind === "addresses"
            ? me !== null || book !== null
            : kind === "messages"
              ? thread !== null
              : data !== null;

    const base = `/${storefrontSlug}/purchases`;

    return (
        <main className="mx-auto flex w-full max-w-2xl flex-col gap-5 px-6 py-12 font-[family-name:var(--sf-font)]">
            <h1 className="text-3xl font-semibold">Purchases</h1>

            {!verified ? (
                <section className="flex flex-col gap-4 rounded-lg border border-current/15 px-4 py-4">
                    <div className="flex flex-col gap-0.5">
                        <h2 className="font-medium">Confirm your email</h2>
                        <p className="text-sm opacity-70">
                            {kind === "messages" ? "Enter your email" : "Enter the email you used at checkout"} and we&apos;ll send a code to show{" "}
                            {kind === "messages"
                                ? `your messages with ${storefront.title}, or start one.`
                                : `your subscriptions and orders from ${storefront.title}.`}
                        </p>
                    </div>
                    <EmailVerification storefrontSlug={storefrontSlug} purpose="purchases" />
                    <div className="flex items-center gap-2 border-t border-current/10 pt-3 text-sm">
                        <span className="opacity-70">Have a Parcely account?</span>
                        <SignInButton mode="modal">
                            <Button variant="unstyled" className="font-medium underline">
                                Sign in
                            </Button>
                        </SignInButton>
                    </div>
                </section>
            ) : (
                <>
                    <div className="flex flex-wrap items-center justify-between gap-3">
                        <LinkTabs
                            themed
                            tabs={[
                                { href: `${base}/subscriptions`, label: "Subscriptions", active: kind === "subscriptions" },
                                { href: `${base}/orders`, label: "Orders", active: kind === "orders" },
                                ...(ships
                                    ? [{ href: `${base}/addresses`, label: "Addresses", active: kind === "addresses" }]
                                    : []),
                                { href: `${base}/messages`, label: "Messages", active: kind === "messages" },
                            ]}
                        />
                        {me ? (
                            <span className="text-sm opacity-70">Signed in as {me.email}</span>
                        ) : (
                            <SignOutPurchasesButton storefrontSlug={storefrontSlug} />
                        )}
                    </div>
                    {cardUpdated && <CardUpdatedNote />}
                    {kind === "addresses" &&
                        (book ? (
                            <AddressBook {...book} />
                        ) : (
                            <p className="rounded-lg border border-dashed border-current/30 px-4 py-8 text-center text-sm opacity-70">
                                Your addresses are saved here once you check out.
                            </p>
                        ))}
                    {thread && <Messages storefront={storefront} thread={thread} />}
                    {kind !== "addresses" && kind !== "messages" && data && (
                        <PurchaseList
                            kind={kind}
                            data={data}
                            page={page}
                            hrefFor={(next) => `${base}/${kind}${next > 1 ? `?page=${next}` : ""}`}
                            showStorefront={false}
                            subscriptionAside={(sub) =>
                                isLive(sub) ? (
                                    <>
                                        {book && (
                                            <>
                                                <UnsupportedAddress subscription={sub} />
                                                <SubscriptionAddress
                                                    subscriptionId={sub.id}
                                                    currentAddressId={sub.shipping_address?.id ?? null}
                                                    book={book}
                                                />
                                            </>
                                        )}
                                        <SubscriptionActions
                                            ending={sub.cancel_at_period_end}
                                            endsOn={cancelEndsOn(sub)}
                                            cancel={cancelMySubscription.bind(null, storefrontSlug, sub.id)}
                                            resume={resumeMySubscription.bind(null, storefrontSlug, sub.id)}
                                            updateCard={updateMyCard.bind(null, storefrontSlug, sub.id)}
                                        />
                                    </>
                                ) : null
                            }
                        />
                    )}
                </>
            )}
        </main>
    );
}

function Messages({ storefront, thread }: { storefront: Storefront; thread: BuyerThread | { error: string } }) {
    if ("error" in thread) return <p className="text-sm whitespace-pre-line text-red-600">{thread.error}</p>;
    return (
        <>
            {thread.messages.length === 0 && !thread.blocked && (
                <p className="text-sm opacity-70">
                    Ask {storefront.title} a question. Replies appear here, and we&apos;ll email you when one arrives.
                </p>
            )}
            <MessageThread messages={thread.messages} viewer="buyer" otherName={storefront.title} />
            {thread.blocked ? (
                <p className="text-sm opacity-70">You can&apos;t message this store.</p>
            ) : (
                <MessageComposer
                    replyTo={thread.messages.at(-1)?.subject ?? null}
                    send={messageSeller.bind(null, storefront.slug)}
                    inputClass={INPUT_CLASS}
                    button={{ className: PRIMARY_CLASS, style: PRIMARY_STYLE }}
                />
            )}
        </>
    );
}
