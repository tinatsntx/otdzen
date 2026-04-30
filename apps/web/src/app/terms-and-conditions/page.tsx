import type { Metadata } from "next";
import { LegalDocument } from "@/components/LegalDocument";
import { termsAndConditions } from "@/lib/legal-pages";
import { buildPageMetadata } from "@/lib/seo";

export const metadata: Metadata = buildPageMetadata({
  description:
    "Read OTDZEN LLC's Terms and Conditions for website, buyer workspace, quote-analysis, communication, and service workflows.",
  path: "/terms-and-conditions",
  title: "Terms and Conditions | OTDZEN",
});

export default function TermsAndConditionsPage() {
  return <LegalDocument document={termsAndConditions} />;
}
