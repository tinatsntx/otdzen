import type { Article, ArticleFaqItem, ArticleSummary } from "@/lib/articles";
import { absoluteUrl, DEFAULT_OG_IMAGE_PATH, SITE_NAME, SITE_URL, SUPPORT_EMAIL } from "@/lib/seo";

type JsonLdObject = Record<string, unknown>;

const organizationId = `${SITE_URL}/#organization`;
const websiteId = `${SITE_URL}/#website`;

export function buildSiteJsonLd(): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@graph": [
      buildOrganizationJsonLd(),
      {
        "@id": websiteId,
        "@type": "WebSite",
        inLanguage: "en-US",
        name: SITE_NAME,
        publisher: {
          "@id": organizationId,
        },
        url: SITE_URL,
      },
    ],
  };
}

export function buildOrganizationJsonLd(): JsonLdObject {
  return {
    "@id": organizationId,
    "@type": "Organization",
    address: {
      "@type": "PostalAddress",
      addressCountry: "US",
      addressLocality: "Dallas",
      addressRegion: "TX",
      postalCode: "75208",
      streetAddress: "539 W. Commerce St #3769",
    },
    email: SUPPORT_EMAIL,
    legalName: "OTDZEN LLC",
    logo: absoluteUrl(DEFAULT_OG_IMAGE_PATH),
    name: SITE_NAME,
    url: SITE_URL,
  };
}

export function buildSoftwareApplicationJsonLd(): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    applicationCategory: "BusinessApplication",
    description:
      "Buyer-side AI car buying negotiation software that audits written dealer quotes, compares clean out-the-door totals, flags add-ons, and keeps buyer approval boundaries explicit.",
    featureList: [
      "Free written dealer quote audit",
      "Clean out-the-door quote comparison",
      "Dealer fee and add-on flags",
      "Masked dealer communication",
      "Buyer-controlled approval gates",
      "Quote evidence and audit trail",
    ],
    inLanguage: "en-US",
    name: SITE_NAME,
    offers: [
      {
        "@type": "Offer",
        category: "Free quote audit",
        price: "0",
        priceCurrency: "USD",
        url: absoluteUrl("/audit"),
      },
      {
        "@type": "Offer",
        category: "Buyer workspace",
        price: "19",
        priceCurrency: "USD",
        url: absoluteUrl("/#pricing"),
      },
      {
        "@type": "Offer",
        category: "Autopilot Buy",
        price: "299",
        priceCurrency: "USD",
        url: absoluteUrl("/#pricing"),
      },
    ],
    operatingSystem: "Web",
    publisher: {
      "@id": organizationId,
    },
    url: SITE_URL,
  };
}

export function buildBreadcrumbJsonLd(items: Array<{ name: string; path: string }>): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: items.map((item, index) => ({
      "@type": "ListItem",
      item: absoluteUrl(item.path),
      name: item.name,
      position: index + 1,
    })),
  };
}

export function buildArticlesCollectionJsonLd(articles: ArticleSummary[]): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@id": `${SITE_URL}/articles#collection`,
        "@type": "CollectionPage",
        description:
          "OTDZEN buyer guides covering out-the-door pricing, finance-office red flags, used-car inspection, first-time car buying, and new-versus-used decisions.",
        inLanguage: "en-US",
        isPartOf: {
          "@id": websiteId,
        },
        name: "OTDZEN Car Buying Guides",
        url: absoluteUrl("/articles"),
      },
      {
        "@type": "ItemList",
        itemListElement: articles.map((article, index) => ({
          "@type": "ListItem",
          item: {
            "@type": "Article",
            description: article.metaDescription,
            headline: article.title,
            url: absoluteUrl(`/articles/${article.slug}`),
          },
          position: index + 1,
        })),
        name: "OTDZEN buyer guide list",
      },
    ],
  };
}

export function buildArticleJsonLd(article: Article): JsonLdObject {
  const articleUrl = absoluteUrl(`/articles/${article.slug}`);

  return {
    "@context": "https://schema.org",
    "@type": "Article",
    "@id": `${articleUrl}#article`,
    abstract: article.quickAnswer,
    articleSection: article.category,
    author: {
      "@type": "Organization",
      name: article.authorName,
      url: SITE_URL,
    },
    dateModified: article.dateModified,
    datePublished: article.datePublished,
    description: article.metaDescription,
    headline: article.title,
    image: absoluteUrl(DEFAULT_OG_IMAGE_PATH),
    inLanguage: "en-US",
    isPartOf: {
      "@id": `${SITE_URL}/articles#collection`,
    },
    keywords: article.tags.join(", "),
    mainEntityOfPage: articleUrl,
    publisher: {
      "@id": organizationId,
    },
    url: articleUrl,
  };
}

export function buildFaqJsonLd(faqItems: ArticleFaqItem[]): JsonLdObject | null {
  if (faqItems.length === 0) {
    return null;
  }

  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: faqItems.map((item) => ({
      "@type": "Question",
      acceptedAnswer: {
        "@type": "Answer",
        text: item.answer,
      },
      name: item.question,
    })),
  };
}

export function buildServiceJsonLd(): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "Service",
    description:
      "A free buyer-side dealer quote audit that parses written car quotes, identifies suspicious fees and add-ons, and produces a cleaner out-the-door comparison.",
    name: "Free Dealer Quote Audit",
    provider: {
      "@id": organizationId,
    },
    serviceType: "Car buying quote audit",
    url: absoluteUrl("/audit"),
  };
}

export function buildAboutPageJsonLd(): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "AboutPage",
    about: {
      "@id": organizationId,
    },
    description:
      "OTDZEN's Trust Center explains protected contact information, written quote records, AI boundaries, approval gates, and buyer-side data handling.",
    inLanguage: "en-US",
    name: "OTDZEN Trust Center",
    url: absoluteUrl("/trust"),
  };
}
