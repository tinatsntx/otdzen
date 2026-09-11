"use client";

import { usePathname } from "next/navigation";
import Script from "next/script";

const DEFAULT_META_PIXEL_ID = "1051729634182882";

// Paths that carry credentials, session state, or buyer-private data in the
// URL (e.g. /auth/reset?token=…) must never fire the pixel — PageView sends
// the full URL, including the query string, to Meta.
const PIXEL_EXCLUDED_PREFIXES = ["/auth", "/app", "/api"];

function getMetaPixelId() {
  const candidate = process.env.NEXT_PUBLIC_META_PIXEL_ID?.trim() || DEFAULT_META_PIXEL_ID;
  return candidate && /^\d{8,32}$/.test(candidate) ? candidate : null;
}

export function MetaPixel() {
  const pathname = usePathname() ?? "";
  const metaPixelId = getMetaPixelId();

  if (
    !metaPixelId ||
    PIXEL_EXCLUDED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))
  ) {
    return null;
  }

  return (
    <>
      <Script id="meta-pixel" strategy="afterInteractive">
        {`
!function(f,b,e,v,n,t,s)
{if(f.fbq)return;n=f.fbq=function(){n.callMethod?
n.callMethod.apply(n,arguments):n.queue.push(arguments)};
if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';
n.queue=[];t=b.createElement(e);t.async=!0;
t.src=v;s=b.getElementsByTagName(e)[0];
s.parentNode.insertBefore(t,s)}(window, document,'script',
'https://connect.facebook.net/en_US/fbevents.js');
fbq('init', '${metaPixelId}');
fbq('track', 'PageView');
        `}
      </Script>
      <noscript
        dangerouslySetInnerHTML={{
          __html: `<img height="1" width="1" style="display:none" src="https://www.facebook.com/tr?id=${metaPixelId}&ev=PageView&noscript=1" />`,
        }}
      />
    </>
  );
}
