'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";
import EmailPicker from "@/components/messaging/emailPicker";
import { countAudience, createCampaign, updateCampaign } from "@/lib/api/messaging/campaignActions";
import type { Campaign, SavedEmail } from "@/types/messaging";
import type { Product } from "@/types/product";
import type { Storefront } from "@/types/storefront";
import { INPUT_CLASS } from "../product/productForm";
import ProductPicker from "../product/productPicker";

// What a datetime-local input takes: local time with no zone.
function localInput(iso: string) {
    const date = new Date(iso);
    return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

export default function MassEmailForm({
    storefront,
    emails,
    products,
    campaign,
    onDone,
}: {
    storefront: Storefront;
    emails: SavedEmail[];
    products: Product[];
    campaign: Campaign | null; // null sets up a new one
    onDone: () => void;
}) {
    const [emailId, setEmailId] = useState<number | null>(campaign?.saved_email.id ?? null);
    const [oneProduct, setOneProduct] = useState(campaign?.audience_product != null);
    const [productId, setProductId] = useState<number | null>(campaign?.audience_product ?? null);
    const [later, setLater] = useState(campaign !== null);
    const [time, setTime] = useState(campaign?.send_at ? localInput(campaign.send_at) : "");
    // Set once counted, which is what swaps the form for the confirm step.
    const [count, setCount] = useState<number | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    const audience = oneProduct ? productId : null;
    const ready = emailId !== null && (!oneProduct || productId !== null) && (!later || time !== "");

    const review = () =>
        startTransition(async () => {
            setError(null);
            const result = await countAudience(storefront.slug, audience);
            if ("error" in result) setError(result.error);
            else setCount(result.count);
        });

    const confirm = () =>
        startTransition(async () => {
            if (emailId === null) return;
            const input = {
                saved_email_id: emailId,
                audience_product: audience,
                is_active: true,
                ...(later ? { send_at: new Date(time).toISOString() } : { send_now: true }),
            };
            const result = campaign
                ? await updateCampaign(storefront.slug, campaign.id, input)
                : await createCampaign(storefront.slug, input);
            if (result) {
                setError(result.error);
                setCount(null);
            } else onDone();
        });

    if (count !== null) {
        return (
            <div className="flex flex-col gap-4 text-sm">
                <p>
                    {later ? "Scheduled for " : "Sends now to "}
                    {later && (
                        <>
                            <strong>{new Date(time).toLocaleString()}</strong>, to{" "}
                        </>
                    )}
                    <strong>
                        {count} buyer{count === 1 ? "" : "s"}
                    </strong>
                    .{later && " Anyone who buys before then is included."}
                </p>
                <p className="text-stone-500">Buyers who unsubscribed or whom you removed are left out.</p>
                <div className="flex justify-end gap-3">
                    <Button variant="outline" disabled={pending} onClick={() => setCount(null)}>
                        Back
                    </Button>
                    <Button disabled={pending || (!later && count === 0)} onClick={confirm}>
                        {later ? "Schedule" : "Send now"}
                    </Button>
                </div>
            </div>
        );
    }

    return (
        <div className="flex flex-col gap-5">
            <EmailPicker
                emails={emails}
                value={emailId}
                onChange={(email) => setEmailId(email.id)}
                storefrontSlug={storefront.slug}
            />

            <fieldset className="flex flex-col gap-2 text-sm">
                <legend className="mb-1 font-medium text-stone-700">Send to</legend>
                <label className="flex items-center gap-2">
                    <input type="radio" checked={!oneProduct} onChange={() => setOneProduct(false)} />
                    Everyone who bought from {storefront.title}
                </label>
                <label className="flex items-center gap-2">
                    <input type="radio" checked={oneProduct} onChange={() => setOneProduct(true)} />
                    Buyers of one product
                </label>
                {oneProduct && (
                    <ProductPicker
                        products={products}
                        value={productId}
                        onChange={setProductId}
                        storefrontSlug={storefront.slug}
                        currency={storefront.currency}
                    />
                )}
            </fieldset>

            <fieldset className="flex flex-col gap-2 text-sm">
                <legend className="mb-1 font-medium text-stone-700">When</legend>
                <label className="flex items-center gap-2">
                    <input type="radio" checked={!later} onChange={() => setLater(false)} />
                    Now
                </label>
                <label className="flex items-center gap-2">
                    <input type="radio" checked={later} onChange={() => setLater(true)} />
                    At a set time
                </label>
                {later && (
                    <input
                        type="datetime-local"
                        value={time}
                        aria-label="Time to send, in your timezone"
                        onChange={(e) => setTime(e.target.value)}
                        className={INPUT_CLASS}
                    />
                )}
            </fieldset>

            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
            <div className="flex justify-end">
                <Button disabled={pending || !ready} onClick={review}>
                    Review
                </Button>
            </div>
        </div>
    );
}
