import type { Metadata } from "next";

export const SITE_NAME = "OTDZEN";
export const SITE_URL = normalizeSiteUrl(process.env.NEXT_PUBLIC_SITE_URL);
export const SUPPORT_EMAIL = "quotes@otdzen.com";
export const BRAND_LOGO_PATH = "/otdzen-icon-mark-light.svg";
export const DEFAULT_OG_IMAGE_PATH = "/og-image.png";

const defaultTitle = "OTDZEN - AI Car Buying Negotiation for Clean Out-the-Door Quotes";
const defaultDescription =
  "Buyer-side AI negotiation for car buyers: clean out-the-door quote comparison, dealer fee flags, protected contact info, and explicit approval controls.";

export const noIndexRobots: Metadata["robots"] = {
  follow: false,
  index: false,
};

export function absoluteUrl(path = "/") {
  if (/^https?:\/\//i.test(path)) {
    return path;
  }

  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${SITE_URL}${normalizedPath}`;
}

export function buildPageMetadata({
  description = defaultDescription,
  images = [absoluteUrl(DEFAULT_OG_IMAGE_PATH)],
  path,
  title = defaultTitle,
  type = "website",
}: {
  description?: string;
  images?: string[];
  path: string;
  title?: string;
  type?: "article" | "website";
}): Metadata {
  const canonicalUrl = absoluteUrl(path);

  return {
    alternates: {
      canonical: canonicalUrl,
    },
    description,
    openGraph: {
      description,
      images: images.map((url) => ({
        alt: `${SITE_NAME} buyer-side AI car buying negotiation`,
        height: 630,
        url,
        width: 1200,
      })),
      locale: "en_US",
      siteName: SITE_NAME,
      title,
      type,
      url: canonicalUrl,
    },
    title,
    twitter: {
      card: "summary_large_image",
      description,
      images,
      title,
    },
  };
}

function normalizeSiteUrl(value: string | undefined) {
  const fallback = "https://otdzen.app";
  const candidate = value?.trim() || fallback;
  return candidate.replace(/\/+$/, "");
}
