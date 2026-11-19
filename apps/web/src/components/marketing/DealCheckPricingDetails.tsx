import Image from "next/image";
import type { ReactNode } from "react";

// Marley's DRAFT v3.1, customer-facing sections 1–3. The 30-day availability
// promise and A8 checkout refund terms were confirmed by Tina (see PRs #99 and #120).
const sampleAlt = "Sample OTDZEN Deal Check Pass workspace view, labeled illustrative data. It shows a made-up 2026 Honda CR-V EX-L AWD, three redacted dealers ranked by clean out-the-door total, four fee flags, a copyable counter message, a scan-usage tally (3 of 5 used), and a 17-check closing audit with illustrative results: 12 clear, 3 flagged, 1 to review, 1 not applicable.";

const inclusions = [
  "Your workspace stays available for at least 30 days",
  "One vehicle workspace",
  "Up to 5 scans. Each uploaded file (PDF, photo, email, or text file) = 1 scan.",
  "A saved leaderboard that compares dealers on the clean out-the-door number, with fee flags",
  "Closing Shield lite: the same full 17-check closing audit as the $29 Closing Shield, run on your final paperwork. Each audit uses 1 of your 5 scans.",
  "Counter suggestions you copy and send yourself",
  "No dealer outreach. OTDZEN does not contact dealers on this pass.",
  "Available to buyers in any state. It isn't limited to Texas.",
];

const exclusions = [
  "A PDF or downloadable report. Your results live in your workspace. The evidence report and PDF come only with the $99 Texas pilot.",
  "Contacting dealers or sending written requests on your behalf. Only the separate $99 Texas pilot would send written requests to dealers you approve. Not open yet. You can apply.",
  "Signing, payment, credit applications, or anything else that moves money for you",
];

const comparison = [
  ["Who does the talking", "You. OTDZEN gives you the board and suggested counters, and no dealer outreach happens.", "OTDZEN sends written requests to dealers you approve"],
  ["Availability", "Available now, one-time checkout", "Not open yet. You can apply. Paid outreach stays off until qualified Texas legal review and operational acceptance are recorded."],
  ["Where", "Any state, not limited to Texas", "Texas buyer, Texas dealers, new vehicles only"],
  ["Scope", "One vehicle, up to 5 scans (1 uploaded file = 1 scan); workspace available for at least 30 days", "One new-car configuration; up to 10 approved dealers in your radius (100 mi default, 250 max); one coordinated counteroffer round to up to 3 dealers"],
  ["Timing", "Results right after upload", "Report within 5 Central Time business days after payment and outreach authorization (weekends and federal holidays excluded)"],
  ["Closing paperwork", "Closing Shield lite: the full 17-check closing audit, 1 scan per audit", "Closing Shield included"],
  ["What you take away", "Results in your workspace. No PDF.", "Evidence report and PDF"],
  ["Not included", "Dealer outreach, PDF report", "Lease negotiation, trade negotiation, deposits, credit applications, signatures, purchase commitments, phone outreach"],
  ["Refunds", "Full refund before work begins on your request; generally non-refundable after (see Terms)", "Proposed automatic refund for zero usable quotes, cancellation before first outreach, or a confirmed duplicate charge. One or two usable quotes count as best-effort delivery."],
  ["Price relationship", "Separate purchase. The $19 is not credited toward the $99.", "Separate purchase. A $19 pass does not reduce the $99 price."],
];

const listStyle = "mt-4 list-disc space-y-3 pl-5 text-sm leading-7 text-[var(--brand-navy)]";
const headingStyle = "text-xl font-semibold text-[var(--brand-navy)]";

export function DealCheckPricingDetails({
  checkoutButton,
  pilotButton,
  showSample = true,
}: {
  checkoutButton: ReactNode;
  pilotButton: ReactNode;
  showSample?: boolean;
}) {
  return (
    <section
      id="deal-check-details"
      aria-labelledby="deal-check-details-heading"
      className="mt-12 break-words rounded-3xl border border-[var(--border-soft)] bg-white p-5 sm:p-8"
    >
      <h3 id="deal-check-details-heading" className="text-2xl font-semibold text-[var(--brand-navy)] sm:text-3xl">
        See exactly what $19 gets you before you pay.
      </h3>

      <div className={showSample ? "mt-8 grid gap-8 lg:grid-cols-2 lg:gap-10" : "mt-8"}>
        {showSample ? <figure className="min-w-0">
          <Image
            src="/sample-report.png"
            width={2400}
            height={4200}
            alt={sampleAlt}
            unoptimized
            className="h-auto w-full rounded-2xl"
          />
          <figcaption className="mt-4 text-sm leading-7 text-[var(--brand-navy)]">
            A sample of what you&apos;ll see in your OTDZEN workspace, which stays available for at least 30 days. One vehicle, with your dealer quotes compared on the clean out-the-door total. Fee flags explained in plain English, a counter message you copy and send yourself, and the full 17-check closing audit on your final paperwork.{" "}
            <em>Sample with made-up data. Not a real dealer offer, and not a prediction of your result.</em>
          </figcaption>
        </figure> : null}

        <div className="min-w-0 space-y-8">
          <div>
            <h4 className={headingStyle}>What you send us</h4>
            <ul className={listStyle}>
              <li>Your dealer quotes and final paperwork for <strong>one vehicle</strong>. You can upload a PDF, a screenshot, a dealer email or a worksheet.</li>
              <li><strong>Each uploaded file uses 1 of your 5 scans, no matter how many pages it has.</strong></li>
              <li>Create a free OTDZEN account so your workspace is saved.</li>
            </ul>
          </div>
          <div>
            <h4 className={headingStyle}>When you get it back</h4>
            <ul className={listStyle}>
              <li>Results right after upload, in your OTDZEN workspace.</li>
              <li>Your workspace stays available for <strong>at least 30 days</strong>, so you can add quotes as they arrive and check the final paperwork before you sign.</li>
            </ul>
          </div>
          <div>
            <h4 className={headingStyle}>What $19 buys (one-time, no subscription)</h4>
            <ul className={listStyle}>
              {inclusions.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </div>
        </div>
      </div>

      <div className="mt-10 grid gap-8 lg:grid-cols-2 lg:gap-10">
        <div className="min-w-0">
          <h4 className={headingStyle}>What $19 does not include</h4>
          <ul className={listStyle}>
            {exclusions.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
        <div className="min-w-0">
          <h4 className={headingStyle}>Refunds, in plain terms</h4>
          <ul className={listStyle}>
            <li>You get a full refund if you cancel before OTDZEN starts work on your request. Our Terms count request-specific quote analysis as starting work, so once OTDZEN has analyzed your first quote or document, the $19 is generally non-refundable.</li>
            <li>If you&apos;re charged in error or charged twice, or a technical problem on our side keeps you from using what you paid for, email <a href="mailto:quotes@otdzen.com" className="font-semibold underline">quotes@otdzen.com</a>. We may issue a full or partial refund or a service credit.</li>
          </ul>
        </div>
      </div>

      <div className="mt-8 rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-ice)] p-5">
        {checkoutButton}
        <p className="mt-4 text-sm font-semibold leading-7 text-[var(--brand-navy)]">
          The $19 Deal Check Pass is its own purchase. It doesn&apos;t start the $99 pilot, it doesn&apos;t contact any dealer, and it isn&apos;t credited toward the $99.
        </p>
        <p className="mt-3 text-sm leading-7 text-[var(--brand-navy)]">
          One-time $19 for one vehicle. Your workspace stays available for at least 30 days after purchase (refunded or disputed charges excepted). Free account required. Buyer-paid. No dealer kickbacks. OTDZEN is software for buyers. It is not a dealership, lender, broker, or insurer.{" "}
          {showSample
            ? "The sample uses made-up data, and your results depend on the quotes you upload."
            : "Your results depend on the quotes you upload."}
        </p>
      </div>

      <div id="deal-check-pilot-comparison" className="mt-10">
        <h4 id="deal-check-comparison-heading" className={headingStyle}>Keeping $19 and $99 clearly separate</h4>
        <p className="mt-4 text-sm leading-7 text-[var(--brand-navy)]">
          <strong>$19 Deal Check Pass (workspace available for at least 30 days):</strong> you compare quotes and send your own messages.{" "}
          <strong>$99 Texas pilot (apply, not yet open):</strong> OTDZEN sends written requests to dealers you approve. Separate purchases. The $19 isn&apos;t credited toward the $99.
        </p>
        <div
          role="region"
          aria-labelledby="deal-check-comparison-heading"
          tabIndex={0}
          className="mt-6 overflow-x-auto rounded-2xl border border-[var(--border-soft)] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[var(--brand-navy)]"
        >
          <table className="w-full min-w-[44rem] border-collapse text-left text-sm leading-7 text-[var(--brand-navy)]">
            <caption className="sr-only">Deal Check Pass: $19 compared with Texas new-car pilot: $99</caption>
            <thead className="bg-[var(--surface-ice)]">
              <tr>
                <th scope="col" className="w-1/5 p-4">Compare</th>
                <th scope="col" className="w-2/5 p-4">Deal Check Pass: $19</th>
                <th scope="col" className="w-2/5 p-4">Texas new-car pilot: $99</th>
              </tr>
            </thead>
            <tbody>
              {comparison.map(([label, dealCheck, pilot]) => (
                <tr key={label} className="border-t border-[var(--border-soft)] align-top">
                  <th scope="row" className="p-4 font-semibold">{label}</th>
                  <td className="p-4">{dealCheck}</td>
                  <td className="p-4">{pilot}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-6 flex flex-wrap justify-end">{pilotButton}</div>
      </div>
    </section>
  );
}
