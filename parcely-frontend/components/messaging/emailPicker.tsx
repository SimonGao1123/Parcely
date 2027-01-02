'use client';

import Link from "next/link";
import Button from "@/components/button";
import type { SavedEmail } from "@/types/messaging";
import EmailPreview from "./emailPreview";

// Cards showing each email rather than a <select>: a name alone doesn't say which
// design it was.
export default function EmailPicker({
    emails,
    value,
    onChange,
    storefrontSlug,
}: {
    emails: SavedEmail[];
    value: number | null;
    onChange: (email: SavedEmail) => void;
    storefrontSlug: string;
}) {
    if (emails.length === 0) {
        return (
            <p className="rounded-lg border border-dashed border-stone-300 px-4 py-6 text-center text-sm text-stone-500">
                No saved emails yet.{" "}
                <Link href={`/${storefrontSlug}/emails/saved/new`} className="underline hover:text-stone-800">
                    Write one
                </Link>{" "}
                first.
            </p>
        );
    }

    return (
        <ul className="grid max-h-80 grid-cols-2 gap-2 overflow-y-auto rounded-lg border border-stone-200 p-2">
            {emails.map((email) => (
                <li key={email.id}>
                    <Button
                        variant="unstyled"
                        aria-pressed={value === email.id}
                        onClick={() => onChange(email)}
                        className={`flex w-full flex-col overflow-hidden rounded-lg border-2 text-left ${
                            value === email.id ? "border-sky-500 bg-sky-50" : "border-stone-200 hover:border-stone-400"
                        }`}
                    >
                        {/* inert, so clicks and tabbing go to the card and not the frame */}
                        <span inert className="block h-28 w-full overflow-hidden border-b border-stone-200">
                            <EmailPreview
                                html={email.preview_html}
                                title={email.name}
                                className="h-56 w-[200%]! max-w-none origin-top-left scale-50"
                            />
                        </span>
                        <span className="w-full truncate px-2 pt-1.5 text-sm text-stone-900">{email.name}</span>
                        <span className="w-full truncate px-2 pb-1.5 text-xs text-stone-500">{email.subject}</span>
                    </Button>
                </li>
            ))}
        </ul>
    );
}
