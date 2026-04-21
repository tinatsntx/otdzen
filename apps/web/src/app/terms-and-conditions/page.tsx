import type { Metadata } from "next";
import { LegalDocument } from "@/components/LegalDocument";
import { termsAndConditions } from "@/lib/legal-pages";

export const metadata: Metadata = {
  title: "Terms and Conditions | OTDZEN",
  description:
    "Read OTDZEN LLC's Terms and Conditions for website, buyer workspace, quote-analysis, communication, and service workflows.",
  alternates: {
    canonical: "/terms-and-conditions",
  },
};

export default function TermsAndConditionsPage() {
  return <LegalDocument document={termsAndConditions} />;
}
