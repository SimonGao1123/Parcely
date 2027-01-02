import { notFound } from "next/navigation";
import EmailEditor from "@/app/(storefront)/_components/editor/emails/emailEditor";
import { requireStorefrontOwner } from "@/app/(storefront)/_components/editor/requireOwner";
import { getSavedEmail } from "@/lib/api/messaging/getMessaging";

export default async function EditEmailPage({
    params,
}: {
    params: Promise<{ storefrontSlug: string; emailId: string }>;
}) {
    const { storefrontSlug, emailId } = await params;
    if (!/^\d+$/.test(emailId)) notFound();
    const [storefront, email] = await Promise.all([
        requireStorefrontOwner(storefrontSlug),
        getSavedEmail(storefrontSlug, Number(emailId)),
    ]);
    return <EmailEditor storefront={storefront} email={email} />;
}
