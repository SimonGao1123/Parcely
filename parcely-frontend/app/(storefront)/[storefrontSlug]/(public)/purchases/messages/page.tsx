import StorePurchasesView from "@/app/(storefront)/_components/purchases/storePurchasesView";

export default async function StoreMessagesPage({ params }: { params: Promise<{ storefrontSlug: string }> }) {
    const { storefrontSlug } = await params;
    return <StorePurchasesView storefrontSlug={storefrontSlug} kind="messages" page={1} />;
}
