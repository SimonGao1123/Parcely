'use client';

import Link from "next/link";
import { useEffect, useState, useTransition } from "react";
import ImagePicker from "@/app/(storefront)/_components/storefront/form/imagePicker";
import { FONT_FAMILIES } from "@/app/(storefront)/_components/storefront/form/styleSelector";
import Button from "@/components/button";
import EmailPreview from "@/components/messaging/emailPreview";
import { previewEmail, saveEmail, sendTestEmail } from "@/lib/api/messaging/savedEmailActions";
import { useUploadFile } from "@/lib/api/s3/uploadFile";
import type { EmailStyle, SavedEmail } from "@/types/messaging";
import type { Storefront } from "@/types/storefront";
import type { FontFamily } from "@/types/style";
import { INPUT_CLASS } from "../product/productForm";
import TextField from "../textField";

const COLORS: { key: "background_color" | "font_color" | "accent_color"; label: string }[] = [
    { key: "background_color", label: "Background" },
    { key: "font_color", label: "Text" },
    { key: "accent_color", label: "Accent" },
];

// Mirrors style_from_storefront in messaging/schema.py.
function storefrontStyle({ style }: Storefront): EmailStyle {
    const opaque = (color: string) =>
        color.length === 9 ? color.slice(0, 7) : color.length === 5 ? color.slice(0, 4) : color;
    return {
        background_color: opaque(style.background_color),
        font_color: opaque(style.font_color),
        accent_color: opaque(style.font_color),
        font_family: style.font_family,
    };
}

export default function EmailEditor({
    storefront,
    email,
}: {
    storefront: Storefront;
    email: SavedEmail | null; // null writes a new one
}) {
    const slug = storefront.slug;
    const { upload, uploading } = useUploadFile();
    const [name, setName] = useState(email?.name ?? "");
    const [subject, setSubject] = useState(email?.subject ?? "");
    const [body, setBody] = useState(email?.body ?? "");
    const [style, setStyle] = useState<EmailStyle>(email?.style ?? storefrontStyle(storefront));

    // A new email starts from the store's logo.
    const storedLogo = email ? email.logo_image : storefront.logo_image;
    const [logoId, setLogoId] = useState<number | null>(storedLogo?.id ?? null);
    const [logoFile, setLogoFile] = useState<File | null>(null);
    const [logoRemoved, setLogoRemoved] = useState(false);

    const [preview, setPreview] = useState<{ subject: string; html: string } | null>(null);
    const [previewError, setPreviewError] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    const draft = { subject, body, style, logo_image_id: logoId };

    useEffect(() => {
        let stale = false;
        const timer = setTimeout(async () => {
            const result = await previewEmail(slug, { subject, body, style, logo_image_id: logoId });
            if (stale) return;
            if ("error" in result) {
                setPreviewError(result.error);
                return;
            }
            setPreviewError(null);
            setPreview(result);
        }, 400);
        return () => {
            stale = true;
            clearTimeout(timer);
        };
    }, [slug, subject, body, style, logoId]);

    // Uploaded when picked rather than on save, so the preview can show it.
    const pickLogo = async (file: File | null) => {
        setLogoFile(file);
        setError(null);
        if (!file) {
            setLogoId(logoRemoved ? null : (storedLogo?.id ?? null));
            return;
        }
        try {
            setLogoId(await upload(file));
        } catch (uploadError) {
            setLogoFile(null);
            setError(uploadError instanceof Error ? uploadError.message : String(uploadError));
        }
    };

    const save = (event: React.FormEvent<HTMLFormElement>) => {
        event.preventDefault();
        startTransition(async () => {
            setError(null);
            setNotice(null);
            // Redirects when it works.
            const result = await saveEmail(slug, email?.id ?? null, { ...draft, name: name.trim() });
            if (result?.error) setError(result.error);
        });
    };

    const test = () =>
        startTransition(async () => {
            setError(null);
            setNotice(null);
            const result = await sendTestEmail(slug, draft);
            if ("error" in result) setError(result.error);
            else setNotice(`Sent a test to ${result.sent_to}.`);
        });

    const ready = Boolean(name.trim() && subject.trim() && body.trim()) && !uploading;

    return (
        <div className="mx-auto grid w-full max-w-6xl gap-8 px-6 py-10 text-stone-800 lg:grid-cols-2">
            <form onSubmit={save} className="flex flex-col gap-5">
                <div className="flex items-center justify-between">
                    <Link href={`/${slug}/emails`} className="text-sm text-stone-600 hover:text-stone-950">
                        ← Back to emails
                    </Link>
                    <h1 className="text-lg font-semibold text-stone-900">{email ? "Edit email" : "New email"}</h1>
                </div>

                <label className="flex flex-col gap-1">
                    <span className="text-sm font-medium text-stone-700">Name</span>
                    <input
                        type="text"
                        value={name}
                        maxLength={100}
                        onChange={(e) => setName(e.target.value)}
                        placeholder="Only you see this"
                        className={INPUT_CLASS}
                    />
                </label>

                <label className="flex flex-col gap-1">
                    <span className="text-sm font-medium text-stone-700">Subject</span>
                    <input
                        type="text"
                        value={subject}
                        maxLength={200}
                        onChange={(e) => setSubject(e.target.value)}
                        className={INPUT_CLASS}
                    />
                </label>

                <div className="flex flex-col gap-1">
                    <TextField value={body} onChange={setBody} />
                    <span className="text-xs text-stone-500">
                        {"{{first_name}}"} and {"{{store_name}}"} are filled in for each buyer. {"{{product_name}}"}{" "}
                        works in purchase emails only.
                    </span>
                </div>

                <fieldset className="flex flex-wrap gap-6">
                    <legend className="mb-2 text-sm font-medium text-stone-700">Brand</legend>
                    {COLORS.map(({ key, label }) => (
                        <label key={key} className="flex items-center gap-2">
                            <span className="text-sm text-stone-600">{label}</span>
                            <input
                                type="color"
                                value={style[key]}
                                onChange={(e) => setStyle({ ...style, [key]: e.target.value })}
                                className="h-8 w-12 cursor-pointer rounded border border-stone-300"
                            />
                        </label>
                    ))}
                    <label className="flex items-center gap-2">
                        <span className="text-sm text-stone-600">Font</span>
                        <select
                            value={style.font_family}
                            onChange={(e) => setStyle({ ...style, font_family: e.target.value as FontFamily })}
                            className="cursor-pointer rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-sm text-stone-700 focus:outline-none"
                        >
                            {FONT_FAMILIES.map((font) => (
                                <option key={font} value={font}>
                                    {font}
                                </option>
                            ))}
                        </select>
                    </label>
                </fieldset>

                <ImagePicker
                    label="Logo"
                    file={logoFile}
                    onChange={pickLogo}
                    existingUrl={logoRemoved ? null : storedLogo?.url}
                    onRemoveExisting={() => {
                        setLogoRemoved(true);
                        setLogoId(null);
                    }}
                />

                {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}
                {notice && <p className="text-sm text-green-700">{notice}</p>}

                <div className="flex gap-3">
                    <Button type="submit" disabled={pending || !ready}>
                        {uploading ? "Uploading logo…" : "Save"}
                    </Button>
                    <Button
                        variant="outline"
                        disabled={pending || uploading || !subject.trim() || !body.trim()}
                        onClick={test}
                    >
                        Send me a test
                    </Button>
                </div>
            </form>

            <section className="flex flex-col gap-2 lg:sticky lg:top-12 lg:self-start">
                <h2 className="text-sm font-medium text-stone-700">Preview</h2>
                <div className="overflow-hidden rounded-lg border border-stone-200">
                    <p className="truncate border-b border-stone-200 bg-stone-50 px-4 py-2 text-sm">
                        {preview?.subject || "No subject"}
                    </p>
                    <EmailPreview html={preview?.html ?? ""} title="Email preview" className="h-[32rem]" />
                </div>
                {previewError && <p className="text-sm whitespace-pre-line text-red-600">{previewError}</p>}
            </section>
        </div>
    );
}
