import EmailEditor from "@/app/(storefront)/_components/editor/emails/emailEditor";
import { requireStorefrontOwner } from "@/app/(storefront)/_components/editor/requireOwner";

export default async function NewEmailPage({ params }: { params: Promise<{ storefrontSlug: string }> }) {
    const { storefrontSlug } = await params;
    return <EmailEditor storefront={await requireStorefrontOwner(storefrontSlug)} email={null} />;
}
