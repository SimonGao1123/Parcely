import Link from "next/link";
import SettingsTabs from "@/app/(storefront)/_components/editor/settingsTabs";
import LinkTabs from "@/components/linkTabs";

export type EmailsView = "saved" | "campaigns" | "inbox";

export default function EmailsFrame({
    storefrontSlug,
    active,
    children,
}: {
    storefrontSlug: string;
    active: EmailsView;
    children: React.ReactNode;
}) {
    const base = `/${storefrontSlug}/emails`;
    return (
        <div className="mx-auto flex w-full max-w-2xl flex-col gap-6 px-6 py-10 text-stone-800">
            <div className="flex items-center justify-between">
                <Link href={`/${storefrontSlug}/settings`} className="text-sm text-stone-600 hover:text-stone-950">
                    ← Back to settings
                </Link>
                <h1 className="text-lg font-semibold text-stone-900">Emails</h1>
            </div>
            <SettingsTabs storefrontSlug={storefrontSlug} active="emails" />
            <LinkTabs
                tabs={[
                    { href: base, label: "Saved emails", active: active === "saved" },
                    { href: `${base}/campaigns`, label: "Mass emails", active: active === "campaigns" },
                    { href: `${base}/inbox`, label: "Inbox", active: active === "inbox" },
                ]}
            />
            {children}
        </div>
    );
}
