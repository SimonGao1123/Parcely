import EmailsFrame from "@/app/(storefront)/_components/editor/emails/emailsFrame";
import MassEmailManager from "@/app/(storefront)/_components/editor/emails/massEmailManager";
import { requireStorefrontOwner } from "@/app/(storefront)/_components/editor/requireOwner";
import Pager, { pageParam } from "@/components/purchases/pager";
import { getMassEmails, getSavedEmails } from "@/lib/api/messaging/getMessaging";
import { getProducts } from "@/lib/api/product/getProducts";

export default async function MassEmailsPage({
    params,
    searchParams,
}: {
    params: Promise<{ storefrontSlug: string }>;
    searchParams: Promise<{ page?: string | string[] }>;
}) {
    const [{ storefrontSlug }, query] = await Promise.all([params, searchParams]);
    const page = pageParam(query.page);
    const [storefront, campaigns, emails, products] = await Promise.all([
        requireStorefrontOwner(storefrontSlug),
        getMassEmails(storefrontSlug, page),
        getSavedEmails(storefrontSlug),
        getProducts(storefrontSlug),
    ]);
    return (
        <EmailsFrame storefrontSlug={storefrontSlug} active="campaigns">
            <MassEmailManager
                storefront={storefront}
                campaigns={campaigns.results}
                emails={emails}
                products={products}
            />
            <Pager data={campaigns} page={page} hrefFor={(next) => `/${storefrontSlug}/emails/campaigns?page=${next}`} />
        </EmailsFrame>
    );
}
