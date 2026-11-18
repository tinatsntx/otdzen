import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { JsonLd } from "@/components/JsonLd";
import { MetaPixel } from "@/components/MetaPixel";
import { buildSiteJsonLd } from "@/lib/structured-data";
import { DEFAULT_OG_IMAGE_PATH, SITE_NAME, SITE_URL, absoluteUrl } from "@/lib/seo";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });

export const metadata: Metadata = {
  applicationName: SITE_NAME,
  description:
    "Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. Then get counter suggestions you send yourself.",
  icons: {
    apple: [{ sizes: "180x180", type: "image/png", url: "/apple-touch-icon.png" }],
    icon: [
      { url: "/favicon.ico" },
      { type: "image/svg+xml", url: "/favicon.svg" },
      { sizes: "32x32", type: "image/png", url: "/favicon-32x32.png" },
      { sizes: "16x16", type: "image/png", url: "/favicon-16x16.png" },
    ],
  },
  manifest: "/site.webmanifest",
  metadataBase: new URL(SITE_URL),
  openGraph: {
    description:
      "Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. Then get counter suggestions you send yourself.",
    images: [
      {
        alt: "Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. Then get counter suggestions you send yourself.",
        height: 630,
        url: absoluteUrl(DEFAULT_OG_IMAGE_PATH),
        width: 1200,
      },
    ],
    locale: "en_US",
    siteName: SITE_NAME,
    title: "OTDZEN - AI Car Buying Negotiation for Clean Out-the-Door Quotes",
    type: "website",
    url: SITE_URL,
  },
  title: "OTDZEN - AI Car Buying Negotiation for Clean Out-the-Door Quotes",
  twitter: {
    card: "summary_large_image",
    description:
      "Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. Then get counter suggestions you send yourself.",
    images: [absoluteUrl(DEFAULT_OG_IMAGE_PATH)],
    title: "OTDZEN - AI Car Buying Negotiation for Clean Out-the-Door Quotes",
  },
};

export const viewport = {
  themeColor: "#0F172A",
};

const siteJsonLd = buildSiteJsonLd();

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className={`${inter.variable} font-sans min-h-screen`}>
        <JsonLd data={siteJsonLd} />
        <MetaPixel />
        {children}
      </body>
    </html>
  );
}
