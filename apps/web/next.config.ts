import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  env: {
    // Explicit local/release version or Render's immutable build commit. Empty
    // stays empty so reporting fails closed rather than inventing a version.
    NEXT_PUBLIC_OTDZEN_APP_VERSION: process.env.OTDZEN_APP_VERSION?.trim() || process.env.RENDER_GIT_COMMIT?.trim() || "",
  },
  async headers() {
    const securityHeaders = [
      {
        key: "Strict-Transport-Security",
        value: "max-age=31536000; includeSubDomains; preload",
      },
      {
        key: "X-Content-Type-Options",
        value: "nosniff",
      },
      {
        key: "Referrer-Policy",
        value: "strict-origin-when-cross-origin",
      },
      {
        key: "Permissions-Policy",
        value: "camera=(), microphone=(), geolocation=(), payment=()",
      },
    ];
    const publicHtmlCacheHeaders = [
      {
        key: "Cache-Control",
        value: "public, max-age=0, s-maxage=3600, stale-while-revalidate=86400",
      },
    ];

    return [
      {
        headers: securityHeaders,
        source: "/:path*",
      },
      ...[
        "/",
        "/articles",
        "/articles/:slug*",
        "/audit",
        "/trust",
        "/privacy-policy",
        "/terms-and-conditions",
        "/robots.txt",
        "/sitemap.xml",
      ].map((source) => ({
        headers: publicHtmlCacheHeaders,
        source,
      })),
      {
        headers: [
          {
            key: "Cache-Control",
            value: "public, max-age=31536000, immutable",
          },
        ],
        source: "/favicon.ico",
      },
    ];
  },
  async redirects() {
    return [
      {
        destination: "https://otdzen.app/:path*",
        has: [
          {
            type: "host",
            value: "www.otdzen.com",
          },
        ],
        permanent: true,
        source: "/:path*",
      },
      {
        destination: "https://otdzen.app/:path*",
        has: [
          {
            type: "host",
            value: "otdzen.com",
          },
        ],
        permanent: true,
        source: "/:path*",
      },
      {
        destination: "https://otdzen.app/:path*",
        has: [
          {
            type: "host",
            value: "www.otdzen.app",
          },
        ],
        permanent: true,
        source: "/:path*",
      },
    ];
  },
  transpilePackages: ["@otdzen/ui"],
};

export default nextConfig;
