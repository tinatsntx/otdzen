"use client";

import { useEffect, useState } from "react";
import type { LaunchPricingPackage } from "@/lib/launch-pricing";
import { readLatestCheckoutAttempt, readLatestCheckoutPackageId } from "@/components/PackageCheckoutButton";
import { PackageCheckoutButton } from "@/components/PackageCheckoutButton";

type PackageCheckoutResumeProps = {
  packages: LaunchPricingPackage[];
};

export function PackageCheckoutResume({ packages }: PackageCheckoutResumeProps) {
  const [packageId, setPackageId] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const attempt = readLatestCheckoutAttempt();
      setPackageId(attempt?.purchaseId ? null : readLatestCheckoutPackageId());
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  const pricingPackage = packages.find((item) => item.id === packageId);
  if (!pricingPackage || !["deal_check_pass", "closing_shield_only"].includes(pricingPackage.id)) {
    return null;
  }

  return (
    <section className="rounded-[1.15rem] border border-[rgba(18,181,203,0.26)] bg-[var(--surface-ice-soft)] px-5 py-4">
      <p className="text-sm font-semibold text-[var(--brand-navy)]">Continue your checkout</p>
      <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
        You selected {pricingPackage.name}. Review the package, then continue to Stripe’s secure checkout when you are ready.
      </p>
      <div className="mt-4">
        <PackageCheckoutButton pricingPackage={pricingPackage} size="sm" />
      </div>
    </section>
  );
}
