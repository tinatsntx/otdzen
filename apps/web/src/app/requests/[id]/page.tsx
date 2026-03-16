import { redirect } from "next/navigation";

export default async function LegacyRequestDetailRedirectPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  redirect(`/app/requests/${id}`);
}
