import MyPurchasesView from "@/app/(main)/_components/myPurchasesView";
import { pageParam } from "@/components/purchases/pager";

export default async function MySubscriptionsPage({
    searchParams,
}: {
    searchParams: Promise<{ page?: string | string[]; card?: string | string[]; storefront?: string | string[] }>;
}) {
    const { page, storefront, card } = await searchParams;
    return (
        <MyPurchasesView
            kind="subscriptions"
            page={pageParam(page)}
            cardUpdated={card === "updated"}
            storefront={typeof storefront === "string" && storefront ? storefront : null}
        />
    );
}
