import type { Metadata } from "next";
import { LegalDocument } from "@/components/LegalDocument";
import { privacyPolicy } from "@/lib/legal-pages";
import { buildPageMetadata } from "@/lib/seo";

export const metadata: Metadata = buildPageMetadata({
  description:
    "Read OTDZEN LLC's Privacy Policy for website, buyer workspace, quote workflow, communication, and data-handling practices.",
  path: "/privacy-policy",
  title: "Privacy Policy | OTDZEN",
});

export default function PrivacyPolicyPage() {
  return <LegalDocument document={privacyPolicy} />;
}
