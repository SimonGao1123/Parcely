'use client';

import { useState, useTransition } from "react";
import Button from "@/components/button";
import EmailPicker from "@/components/messaging/emailPicker";
import { createCampaign, deleteCampaign, updateCampaign } from "@/lib/api/messaging/campaignActions";
import type { ActionResult, Campaign, SavedEmail } from "@/types/messaging";
import Modal from "../modal";

// The email a buyer gets on their first purchase of this plan. Renewals send nothing.
export default function PlanEmail({
    storefrontSlug,
    planId,
    campaign,
    emails,
}: {
    storefrontSlug: string;
    planId: number;
    campaign: Campaign | undefined;
    emails: SavedEmail[];
}) {
    const [picking, setPicking] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    const run = (action: () => Promise<ActionResult>) =>
        startTransition(async () => {
            const result = await action();
            setError(result?.error ?? null);
            if (!result) setPicking(false);
        });

    return (
        <div className="flex flex-col gap-1 pl-4 text-xs text-stone-500">
            <div className="flex flex-wrap items-center gap-3">
                <span className="flex-1">
                    Purchase email:{" "}
                    {campaign ? `${campaign.saved_email.name}${campaign.is_active ? "" : " (paused)"}` : "none"}
                </span>
                <Button variant="link" className="text-xs" disabled={pending} onClick={() => setPicking(true)}>
                    {campaign ? "Change" : "Set"}
                </Button>
                {campaign && (
                    <>
                        <Button
                            variant="link"
                            className="text-xs"
                            disabled={pending}
                            onClick={() =>
                                run(() =>
                                    updateCampaign(storefrontSlug, campaign.id, { is_active: !campaign.is_active }),
                                )
                            }
                        >
                            {campaign.is_active ? "Pause" : "Resume"}
                        </Button>
                        <Button
                            variant="link"
                            className="text-xs"
                            disabled={pending}
                            onClick={() => run(() => deleteCampaign(storefrontSlug, campaign.id))}
                        >
                            Remove
                        </Button>
                    </>
                )}
            </div>
            {error && !picking && <p className="whitespace-pre-line text-red-600">{error}</p>}

            {picking && (
                <Modal open onClose={() => setPicking(false)} title="Purchase email">
                    <div className="flex flex-col gap-3">
                        <p className="text-sm text-stone-600">
                            Sent when someone first buys this plan or starts its trial, not when it renews.
                        </p>
                        <EmailPicker
                            emails={emails}
                            value={campaign?.saved_email.id ?? null}
                            storefrontSlug={storefrontSlug}
                            onChange={(email) =>
                                run(() =>
                                    campaign
                                        ? updateCampaign(storefrontSlug, campaign.id, { saved_email_id: email.id })
                                        : createCampaign(storefrontSlug, { saved_email_id: email.id, plan: planId }),
                                )
                            }
                        />
                        {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
                    </div>
                </Modal>
            )}
        </div>
    );
}
