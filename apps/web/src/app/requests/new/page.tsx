import { redirect } from "next/navigation";

export default function LegacyNewRequestRedirectPage() {
  redirect("/app/requests/new");
}
