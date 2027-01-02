'use client';

import Link from "next/link";
import { useState, useTransition } from "react";
import Button from "@/components/button";
import LocalTime from "@/components/messaging/localTime";
import StatusBadge from "@/components/purchases/statusBadge";
import { deleteCampaign, updateCampaign } from "@/lib/api/messaging/campaignActions";
import type { ActionResult, Campaign, SavedEmail } from "@/types/messaging";
import type { Product } from "@/types/product";
import type { Storefront } from "@/types/storefront";
import Modal from "../modal";
import MassEmailForm from "./massEmailForm";

function status(campaign: Campaign) {
    if (!campaign.started_at) {
        return campaign.is_active
            ? ({ label: "Scheduled", tone: "good" } as const)
            : ({ label: "Paused", tone: "warn" } as const);
    }
    return campaign.queued_count > 0
        ? ({ label: "Sending", tone: "good" } as const)
        : ({ label: "Sent", tone: "muted" } as const);
}

export default function MassEmailManager({
    storefront,
    campaigns,
    emails,
    products,
}: {
    storefront: Storefront;
    campaigns: Campaign[];
    emails: SavedEmail[];
    products: Product[];
}) {
    const [editing, setEditing] = useState<Campaign | "new" | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    const run = (action: () => Promise<ActionResult>) =>
        startTransition(async () => {
            const result = await action();
            setError(result?.error ?? null);
        });

    const hasAddress = Boolean(storefront.mailing_address?.trim());

    return (
        <>
            {!hasAddress && (
                <p className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-800">
                    Marketing email has to show your mailing address.{" "}
                    <Link href={`/${storefront.slug}/settings`} className="underline">
                        Add it in Settings
                    </Link>{" "}
                    to send one.
                </p>
            )}

            {campaigns.length === 0 ? (
                <p className="rounded-lg border border-dashed border-stone-300 px-4 py-8 text-center text-sm text-stone-500">
                    No mass emails yet.
                </p>
            ) : (
                <ul className="flex flex-col divide-y divide-stone-200 rounded-lg border border-stone-200 bg-white">
                    {campaigns.map((campaign) => (
                        <li key={campaign.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                            <div className="flex min-w-0 flex-1 flex-col gap-1">
                                <div className="flex items-center gap-2">
                                    <span className="truncate text-sm font-medium text-stone-900">
                                        {campaign.saved_email.name}
                                    </span>
                                    <StatusBadge {...status(campaign)} />
                                </div>
                                <span className="text-xs text-stone-500">
                                    {campaign.send_at && <LocalTime iso={campaign.send_at} />}
                                    {" · "}
                                    {campaign.audience_product_name
                                        ? `Buyers of ${campaign.audience_product_name}`
                                        : "All buyers"}
                                    {campaign.started_at &&
                                        ` · ${campaign.sent_count} sent` +
                                            (campaign.queued_count ? ` · ${campaign.queued_count} waiting` : "") +
                                            (campaign.failed_count ? ` · ${campaign.failed_count} failed` : "")}
                                </span>
                            </div>
                            {!campaign.started_at && (
                                <div className="flex gap-3">
                                    {campaign.is_active && (
                                        <Button
                                            variant="link"
                                            disabled={pending}
                                            onClick={() =>
                                                run(() =>
                                                    updateCampaign(storefront.slug, campaign.id, { is_active: false }),
                                                )
                                            }
                                        >
                                            Pause
                                        </Button>
                                    )}
                                    {/* Saving turns a paused one back on, after showing who it reaches. */}
                                    <Button variant="link" disabled={pending} onClick={() => setEditing(campaign)}>
                                        {campaign.is_active ? "Edit" : "Resume"}
                                    </Button>
                                    <Button
                                        variant="link"
                                        disabled={pending}
                                        className="text-red-600 hover:text-red-800"
                                        onClick={() => {
                                            if (window.confirm("Delete this mass email? It won't be sent.")) {
                                                run(() => deleteCampaign(storefront.slug, campaign.id));
                                            }
                                        }}
                                    >
                                        Delete
                                    </Button>
                                </div>
                            )}
                        </li>
                    ))}
                </ul>
            )}

            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}

            <Button disabled={!hasAddress} onClick={() => setEditing("new")} className="self-start">
                New mass email
            </Button>

            {editing && (
                <Modal open onClose={() => setEditing(null)} title={editing === "new" ? "New mass email" : "Edit mass email"}>
                    <MassEmailForm
                        storefront={storefront}
                        emails={emails}
                        products={products}
                        campaign={editing === "new" ? null : editing}
                        onDone={() => setEditing(null)}
                    />
                </Modal>
            )}
        </>
    );
}
