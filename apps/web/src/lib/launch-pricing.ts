import launchPricingData from "../../../../packages/core/launch_pricing.json";

export type LaunchPricingPackage = {
  id: string;
  name: string;
  price_cents: number;
  price_label: string;
  billing_label: string;
  short_description: string;
  included: string[];
  cta_label: string;
  href: string;
  availability: "available" | "later";
  is_primary: boolean;
};

export type LaunchPricingConfig = {
  version: string;
  model: "one_time_per_vehicle";
  planned_billing_provider: "stripe";
  headline: string;
  subheadline: string;
  assurances: string[];
  packages: LaunchPricingPackage[];
  optional_add_ons: LaunchPricingPackage[];
  compatibility_note: string;
};

export const launchPricing = launchPricingData as LaunchPricingConfig;

export const launchPricingPackages = launchPricing.packages;

export const publicLaunchPricingPackages = launchPricingPackages.filter(
  (pricingPackage) => pricingPackage.availability === "available",
);
