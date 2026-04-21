import type { Metadata } from "next";
import { LegalDocument } from "@/components/LegalDocument";
import { privacyPolicy } from "@/lib/legal-pages";

export const metadata: Metadata = {
  title: "Privacy Policy | OTDZEN",
  description:
    "Read OTDZEN LLC's Privacy Policy for website, buyer workspace, quote workflow, communication, and data-handling practices.",
  alternates: {
    canonical: "/privacy-policy",
  },
};

export default function PrivacyPolicyPage() {
  return <LegalDocument document={privacyPolicy} />;
}
