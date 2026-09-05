import launchPricingData from "../../../../packages/core/launch_pricing.json";

export type LaunchPricingPackage = {
  id: string;
  name: string;
  price_cents: number;
  price_label: string;
  billing_label: string;
  buyer_moment: string;
  short_description: string;
  included: string[];
  cta_label: string;
  href: string;
  availability: "available" | "waitlist" | "later";
  is_primary: boolean;
};

export type LaunchPricingCheckoutContract = {
  phase: "limited_live";
  provider: "stripe";
  stripe_api_version: string;
  recommended_surface: "checkout_sessions";
  mode: "payment";
  supported_package_ids: string[];
  blocked_current_phase: string[];
  approval_invariant: string;
};

export type LaunchPricingConfig = {
  version: string;
  model: "one_time_per_vehicle";
  planned_billing_provider: "stripe";
  future_checkout_contract: LaunchPricingCheckoutContract;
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
  (pricingPackage) => pricingPackage.availability !== "later",
).sort((left, right) => Number(right.is_primary) - Number(left.is_primary));
