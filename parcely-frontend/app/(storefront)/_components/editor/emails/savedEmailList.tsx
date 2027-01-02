'use client';

import Link from "next/link";
import { useState, useTransition } from "react";
import Button from "@/components/button";
import EmailPreview from "@/components/messaging/emailPreview";
import { deleteSavedEmail } from "@/lib/api/messaging/savedEmailActions";
import type { SavedEmail } from "@/types/messaging";

export default function SavedEmailList({
    storefrontSlug,
    emails,
}: {
    storefrontSlug: string;
    emails: SavedEmail[];
}) {
    const [pending, startTransition] = useTransition();
    const [error, setError] = useState<string | null>(null);

    const remove = (email: SavedEmail) => {
        if (!window.confirm(`Delete "${email.name}"? Emails already sent aren't affected.`)) return;
        startTransition(async () => {
            const result = await deleteSavedEmail(storefrontSlug, email.id);
            setError(result?.error ?? null);
        });
    };

    return (
        <>
            {emails.length === 0 ? (
                <p className="rounded-lg border border-dashed border-stone-300 px-4 py-8 text-center text-sm text-stone-500">
                    No saved emails yet. Write one to send when someone buys a plan, or to all your buyers.
                </p>
            ) : (
                <ul className="flex flex-col gap-4">
                    {emails.map((email) => (
                        <li key={email.id} className="overflow-hidden rounded-lg border border-stone-200">
                            <EmailPreview html={email.preview_html} title={email.name} className="h-48" />
                            <div className="flex items-center gap-3 border-t border-stone-200 bg-white px-4 py-3">
                                <div className="flex min-w-0 flex-1 flex-col">
                                    <span className="truncate text-sm font-medium text-stone-900">{email.name}</span>
                                    <span className="truncate text-xs text-stone-500">{email.subject}</span>
                                </div>
                                <Link
                                    href={`/${storefrontSlug}/emails/saved/${email.id}`}
                                    className="text-sm text-stone-500 underline hover:text-stone-800"
                                >
                                    Edit
                                </Link>
                                <Button
                                    variant="link"
                                    disabled={pending}
                                    onClick={() => remove(email)}
                                    className="text-red-600 hover:text-red-800"
                                >
                                    Delete
                                </Button>
                            </div>
                        </li>
                    ))}
                </ul>
            )}
            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
            <Link
                href={`/${storefrontSlug}/emails/saved/new`}
                className="self-start rounded-lg bg-stone-800 px-4 py-2 text-sm text-stone-50 hover:bg-stone-950"
            >
                New email
            </Link>
        </>
    );
}
