import EmailsFrame from "@/app/(storefront)/_components/editor/emails/emailsFrame";
import SavedEmailList from "@/app/(storefront)/_components/editor/emails/savedEmailList";
import { requireStorefrontOwner } from "@/app/(storefront)/_components/editor/requireOwner";
import { getSavedEmails } from "@/lib/api/messaging/getMessaging";

export default async function SavedEmailsPage({ params }: { params: Promise<{ storefrontSlug: string }> }) {
    const { storefrontSlug } = await params;
    const [, emails] = await Promise.all([
        requireStorefrontOwner(storefrontSlug),
        getSavedEmails(storefrontSlug),
    ]);
    return (
        <EmailsFrame storefrontSlug={storefrontSlug} active="saved">
            <SavedEmailList storefrontSlug={storefrontSlug} emails={emails} />
        </EmailsFrame>
    );
}
