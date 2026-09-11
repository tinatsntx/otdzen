export type LegalPageContent = {
  slug: string;
  title: string;
  effectiveDate: string;
  description: string;
  markdown: string;
};

const effectiveDate = "April 22, 2026";

const smsOptInCopy =
  "By checking this box, I agree to receive recurring text messages from OTDZEN about my active vehicle quote request. Message frequency varies. Message and data rates may apply. Reply HELP for help and STOP to cancel. Consent is not a condition of purchase. See Privacy Policy and Terms and Conditions.";

export const privacyPolicy: LegalPageContent = {
  slug: "privacy-policy",
  title: "OTDZEN LLC Privacy Policy",
  effectiveDate,
  description:
    "How OTDZEN collects, uses, discloses, retains, and protects information across the website, buyer workspace, quote workflows, and service communications.",
  markdown: String.raw`OTDZEN LLC Privacy Policy

Effective Date: April 22, 2026

OTDZEN LLC ("OTDZEN," "we," "us," or "our") operates a buyer-side, dealer-independent vehicle negotiation platform for new-car purchase workflows. OTDZEN helps users request, review, compare, normalize, and negotiate itemized out-the-door vehicle quotes through digital channels. This Privacy Policy explains how we collect, use, disclose, retain, and protect information when you use our website, products, services, and related communications, including at https://otdzen.app, the OTDZEN buyer workspace, our Trust Center, our support channels, and active quote-request communications that OTDZEN manages on your behalf.

Please read this Privacy Policy carefully. By using OTDZEN, you acknowledge that you have read and understood this Privacy Policy.

Pilot availability notice (September 5, 2026): the proposed $99 Texas new-car negotiation pilot is not available for paid outreach until qualified legal review and operational acceptance are recorded. Its proposed data sharing is limited to the buyer-approved vehicle configuration, search area, written offer request and masked reply channel with the approved dealers. Identity documents, credit data and other buyers' records are not part of that dealer outreach. Proposed pilot scope does not automatically change an existing purchase or authorization.

1. Who We Are

OTDZEN LLC provides buyer-side software and workflow tools designed to help vehicle purchasers organize and negotiate new-car deals through digital channels. OTDZEN is not the dealer selling the vehicle, and OTDZEN is not your lender or insurer. OTDZEN's role is to provide software, automation, analysis, communication tooling, and approval-gated workflows that help you evaluate and manage vehicle quote activity.

If you have privacy or trust questions, contact us at quotes@otdzen.com.

2. Scope of This Privacy Policy

This Privacy Policy applies to information we collect:
- when you visit or interact with the OTDZEN website or buyer workspace;
- when you create an account or submit a vehicle request;
- when you upload files, screenshots, emails, quotes, worksheets, or other artifacts;
- when you communicate with us by email, web form, webchat, support request, or opt-in SMS;
- when OTDZEN logs or manages communications with dealerships in connection with an active, customer-authorized quote request; and
- when you use related features such as quote parsing, fee review, approval gates, or audit records.

This Privacy Policy does not govern information practices of independent dealerships, financing providers, insurers, payment processors, or other third parties that you may interact with through or alongside OTDZEN. Their own terms and privacy practices apply to their services.

3. Information We Collect

A. Information you provide directly

This may include:
- name, email address, phone number, state, city, ZIP code, and account credentials;
- vehicle preferences, target out-the-door price, financing mode, trade-in details you choose to provide, deal-breakers, and other request information;
- communications you send to us or through the service;
- support inquiries, survey responses, or feedback;
- billing details you provide through the live Deal Check Pass or Closing Shield Only checkout or an account management interface; and
- any other information you choose to submit.

Stripe processes the live one-time checkout for Deal Check Pass and Closing Shield Only. Autopilot Buy is sold through a dedicated Texas pilot activation checkout that stays gated on recorded launch reviews, and OTDZEN does not offer a public subscription checkout.

B. Uploaded documents and files

When you use quote-analysis or negotiation features, you may upload or provide:
- screenshots;
- PDFs;
- email files such as .eml files;
- dealer worksheets;
- buyer's orders, retail installment contracts, lease worksheets, or similar closing paperwork;
- photos or images that contain pricing or vehicle details; and
- other text or file content you ask us to analyze.

These materials may contain personal information, dealership information, vehicle details, pricing lines, financing terms, or other commercial content.

C. Communications content and metadata

We collect content and related metadata from communications associated with OTDZEN, including:
- support emails and support request content;
- dealership communication records associated with active vehicle quote requests;
- message subject lines, timestamps, delivery status, routing details, and associated artifacts;
- reply threading information such as message identifiers and reference metadata;
- opt-in and opt-out records for service-related messaging; and
- records of approvals, rejections, acknowledgements, or similar buyer actions.

D. Dealer communication records

If you authorize OTDZEN to help manage quote requests, OTDZEN may store records of dealership communications and related artifacts, including:
- dealership names, rooftop details, domains, and contact paths;
- quote responses, clarifications, and add-on disclosures;
- normalized fee lines and pricing breakdowns;
- screenshots, transcripts, or structured summaries generated from digital communication channels; and
- audit records showing what was sent, received, parsed, flagged, approved, or held.

E. Device, log, usage, analytics, and cookie-type data

We and our service providers may automatically collect certain technical information, such as:
- IP address;
- browser type, device type, operating system, and language settings;
- referring URLs, pages viewed, interaction data, and timestamps;
- crash, performance, and diagnostic data;
- cookie, local storage, or similar identifiers; and
- security, anti-abuse, or fraud-prevention signals.

We use this information to operate, secure, maintain, and improve the service.

4. How We Use Information

We use information for the following purposes:
- to provide, operate, and maintain OTDZEN;
- to create and manage accounts and vehicle requests;
- to analyze uploaded files, parse quotes, identify fees, and generate buyer-facing summaries, flags, and recommendations;
- to manage, log, route, and document communications related to active vehicle quote requests;
- to enforce buyer approval gates around deposits, financing applications, identity release, title actions, contract steps, and signatures;
- to provide support, respond to questions, and communicate with you;
- to process billing, one-time purchases, cancellations, and refunds for live Deal Check Pass and Closing Shield Only checkout;
- to monitor security, detect abuse, prevent fraud, and enforce our Terms and Conditions;
- to perform analytics, debugging, quality assurance, and product improvement;
- to create audit trails, maintain business records, and support compliance obligations; and
- to comply with legal obligations or protect rights, safety, and property.

5. AI, Automation, and Quote-Analysis Disclosures

OTDZEN uses automated systems and may use AI-assisted tools to support functions such as:
- text extraction from uploaded content;
- quote parsing and normalization;
- fee classification and flagging;
- communications drafting, summarization, or analysis; and
- comparison, scoring, or next-step recommendations.

These tools can help organize and interpret information, but they may not be perfect. Uploaded content may be incomplete, low quality, inconsistent, or ambiguous, and automated outputs can contain errors. Buyers remain responsible for reviewing quoted prices, fees, financing terms, paperwork, and any proposed next steps before acting.

OTDZEN is designed to require explicit buyer approval for higher-risk actions involving money, credit, identity release, title movement, contract acceptance, or signature.

6. How We Disclose Information

We do not sell your personal information.

A. Service providers and processors

We may share information with vendors and service providers that help us operate OTDZEN, such as providers that support hosting, storage, communications, analytics, customer support, payment processing, security, logging, AI-assisted processing, or infrastructure operations. These parties may use information only as reasonably necessary to provide services to us, subject to contractual and operational restrictions.

B. Dealership and transaction-related disclosures

If you authorize OTDZEN to assist with an active vehicle request, OTDZEN may disclose information that is reasonably necessary to communicate with dealerships, obtain quotes, clarify pricing, or advance the request in a buyer-authorized manner. Depending on the workflow and your settings, this may include request details, vehicle preferences, negotiation context, or limited contact information where release is necessary and authorized.

C. Legal, compliance, and safety purposes

We may disclose information if we believe disclosure is reasonably necessary to:
- comply with applicable law, regulation, legal process, or enforceable governmental request;
- protect the rights, property, or safety of OTDZEN, our users, dealerships, service providers, or others;
- investigate fraud, abuse, or security incidents; or
- enforce our agreements and policies.

D. Business transfers

If OTDZEN is involved in a merger, acquisition, financing, restructuring, sale of assets, or similar corporate transaction, information may be disclosed as part of the transaction, subject to applicable confidentiality and legal requirements.

7. SMS and Messaging Privacy Disclosures

Where OTDZEN offers SMS, it is intended for opt-in, customer-care style communications tied to an active buyer-authorized vehicle quote request or support interaction. SMS is not general marketing signup and is not voice-call consent.

If you choose to opt in to SMS:
- message frequency varies;
- message and data rates may apply;
- you can reply STOP to opt out;
- you can reply HELP for help; and
- SMS consent is not a condition of purchase.

Public SMS opt-in flow

Buyer end users opt in by visiting https://otdzen.app, starting or updating a vehicle quote request, entering their mobile number, and separately checking an unchecked consent box agreeing to receive recurring SMS from OTDZEN about that active request. At the time of collection, OTDZEN discloses that message frequency varies, message and data rates may apply, consent is not a condition of purchase, and that users can reply HELP for help or STOP to opt out. The opt-in language links to the Privacy Policy at https://otdzen.app/privacy-policy and the Terms and Conditions at https://otdzen.app/terms-and-conditions.

The current SMS opt-in language is: "${smsOptInCopy}"

We keep records of consent, messaging preferences, message history, delivery status, and opt-out activity where appropriate.

No mobile information will be shared with third parties or affiliates for their marketing or promotional purposes.

Information may be shared with service providers that support operational functions such as messaging delivery, customer support, or technical infrastructure. Text messaging originator opt-in data, consent records, and related mobile messaging information are not shared with third parties except as necessary to provide messaging services, comply with law, or protect rights and safety.

8. Data Retention

We retain information for as long as reasonably necessary for the purposes described in this Privacy Policy, including to:
- provide the service and maintain the buyer workspace;
- preserve quote, approval, and audit records;
- support security, fraud prevention, and dispute resolution;
- comply with legal, tax, accounting, or regulatory obligations; and
- enforce our agreements.

Retention periods can vary depending on the type of information, the nature of the request, and legal requirements. When information is no longer reasonably needed, we will delete, de-identify, or archive it in accordance with our retention practices, except where continued retention is required or permitted by law. Backup copies may persist for a limited period after deletion.

9. Security

We use administrative, technical, and organizational safeguards designed to protect information appropriate to the nature of the data and the service. No method of transmission or storage is completely secure, and we cannot guarantee absolute security. You should use reasonable care in protecting your credentials and devices and notify us promptly if you believe your account or information has been compromised.

10. Your Choices and Rights

Depending on your relationship with OTDZEN and where you live, you may have choices regarding your information, including the ability to:
- access, review, or update certain account information;
- change messaging preferences;
- archive or delete certain requests or uploaded content;
- request account deletion, subject to legal and operational exceptions;
- opt out of non-essential communications; and
- manage cookies or similar technologies through browser settings where available.

To request privacy assistance, access, correction, or deletion, contact quotes@otdzen.com. We may need to verify your identity before processing certain requests. We may deny or limit requests where permitted by law, including where retention is necessary for security, legal compliance, fraud prevention, dispute resolution, or completion of business records.

11. State Privacy Rights

Some U.S. state privacy laws may provide residents with rights to request access to, correction of, deletion of, or information about certain personal information we maintain, and to appeal certain decisions regarding those requests. Rights and exceptions vary by state and by the nature of the information involved.

OTDZEN does not sell personal information and does not share mobile information with third parties or affiliates for their marketing or promotional purposes.

Residents seeking to exercise applicable privacy rights may contact quotes@otdzen.com. We may request information necessary to verify identity and to understand the scope of the request.

12. Children's Privacy

OTDZEN is not directed to children under 13, and we do not knowingly collect personal information from children under 13. If we learn that we have collected personal information from a child under 13 without appropriate authorization, we will take reasonable steps to delete it. If you believe a child under 13 has provided us personal information, contact quotes@otdzen.com.

13. Cross-Border Use

OTDZEN is intended for users in the United States. If you access the service from outside the United States, you understand that your information may be processed and stored in the United States or other locations where our service providers operate, subject to applicable law.

14. Changes to This Privacy Policy

We may update this Privacy Policy from time to time. If we make material changes, we will update the Effective Date above and may provide additional notice where appropriate. Your continued use of OTDZEN after an updated Privacy Policy becomes effective means the updated Privacy Policy will apply going forward.

15. Contact Us

OTDZEN LLC
539 W. Commerce St #3769
Dallas, TX 75208
Email: quotes@otdzen.com

If you have questions about this Privacy Policy or OTDZEN's privacy practices, contact us at quotes@otdzen.com.`,
};

export const termsAndConditions: LegalPageContent = {
  slug: "terms-and-conditions",
  title: "OTDZEN LLC Terms and Conditions",
  effectiveDate,
  description:
    "The terms governing access to and use of OTDZEN's website, buyer workspace, quote-analysis tools, communications workflows, and related services.",
  markdown: String.raw`OTDZEN LLC Terms and Conditions

Effective Date: April 22, 2026

Pilot availability notice (September 5, 2026): the proposed $99 Texas new-car pilot remains unavailable for paid outreach pending qualified legal review and operational acceptance. The proposed one-engagement scope includes up to ten approved dealers, a single coordinated counteroffer round and Closing Shield. Five Central Time business days begin after payment and outreach authorization; weekends and federal holidays are excluded. Zero usable quotes, cancellation before first outreach and confirmed duplicate charges qualify for the proposed automatic refunds; one or two usable quotes receive best-effort delivery and disputes require review. These proposed terms do not amend historical purchases or authorize outreach. The complete reviewed contract must be accepted separately before purchase.

These Terms and Conditions ("Terms") are a binding agreement between you and OTDZEN LLC ("OTDZEN," "we," "us," or "our") governing your access to and use of the OTDZEN website, buyer workspace, quote-analysis tools, communications tools, Trust Center, support channels, and related products and services available through https://otdzen.app and related OTDZEN properties.

By accessing or using OTDZEN, creating an account, uploading materials, submitting a request, or using any service-related communication feature, you agree to these Terms. If you do not agree, do not use OTDZEN.

1. Eligibility and Account Responsibilities

You may use OTDZEN only if you are legally able to enter into a binding agreement and are using the service in compliance with applicable law. If you use OTDZEN on behalf of another person or entity, you represent that you have authority to bind that person or entity to these Terms.

You are responsible for:
- providing accurate, current, and complete information;
- maintaining the confidentiality of your account credentials;
- controlling access to your devices and account;
- promptly updating account information when it changes; and
- all activity that occurs under your account, except to the extent caused by our breach of these Terms or applicable law.

We may suspend or terminate access if we reasonably believe your account is being used unlawfully, fraudulently, abusively, or in a way that creates risk for OTDZEN or others.

2. Description of the Service

OTDZEN is buyer-side software designed to help users organize and negotiate new-car purchase workflows through digital channels. Depending on the features you use, OTDZEN may allow you to:
- create a vehicle request;
- upload or paste quote materials;
- analyze, normalize, and compare pricing information;
- review add-ons, fees, and closing drift;
- document dealership communications;
- route active request communications through approved digital channels; and
- manage buyer approvals for higher-risk actions.

OTDZEN is not the dealership selling the vehicle. OTDZEN is not a lender, insurer, dealership, financing source, or guarantor of any transaction. OTDZEN does not manufacture, inventory, own, or deliver vehicles. Unless expressly stated in a separate state-specific disclosure, OTDZEN provides software, workflow, analysis, and communication tools and does not become the seller, creditor, or insurer in any vehicle transaction.

3. No Guarantee of Savings, Quotes, Inventory, or Completion

OTDZEN does not guarantee:
- that you will obtain quotes from any dealership;
- that any quoted price, fee breakdown, rebate, financing term, or availability will remain accurate or available;
- that a dealership will respond, honor a quote, match a competitor, or complete a transaction;
- that inventory shown or referenced will still be available;
- that using OTDZEN will produce savings; or
- that any transaction will close.

Quotes, parsed economics, fee flags, rankings, summaries, recommendations, negotiation suggestions, and automated drafts may contain errors, omissions, or misinterpretations. You must review all pricing, deal terms, financing terms, contracts, and paperwork before acting.

4. Buyer Approval Gates and High-Risk Actions

OTDZEN is designed to keep the buyer in control at key decision points. Unless OTDZEN clearly tells you otherwise in writing, OTDZEN does not have authority to make the following decisions for you without your explicit approval:
- authorizing a deposit or payment;
- submitting a financing or credit application;
- releasing identity or sensitive information beyond what you have authorized;
- authorizing title, registration, or trade-related actions;
- accepting a purchase order, retail installment contract, lease agreement, or similar binding document;
- signing documents; or
- making other legally or financially binding commitments.

If you proceed with any such step, you remain responsible for reviewing the action and its consequences.

5. Communications and Consent

A. Service communications

You agree that OTDZEN may send you service-related communications by email, in-product notice, or other channels reasonably necessary to operate the service, including request updates, support messages, confirmations, security notifications, and approval prompts.

B. Optional SMS

Where SMS is offered, it is intended for opt-in, customer-care style communications tied to an active buyer-authorized vehicle quote request or support interaction. SMS is not general marketing signup and is not voice-call consent. If you opt in to SMS:
- message frequency varies;
- message and data rates may apply;
- you can reply STOP to opt out;
- you can reply HELP for help; and
- SMS consent is not a condition of purchase.

By providing a phone number and opting in, you represent that you are authorized to receive messages at that number. You are responsible for any charges imposed by your mobile carrier.

Public SMS opt-in flow

Buyer end users opt in by visiting https://otdzen.app, starting or updating a vehicle quote request, entering their mobile number, and separately checking an unchecked consent box agreeing to receive recurring SMS from OTDZEN about that active request. At the time of collection, OTDZEN discloses that message frequency varies, message and data rates may apply, consent is not a condition of purchase, and that users can reply HELP for help or STOP to opt out. The opt-in language links to the Privacy Policy at https://otdzen.app/privacy-policy and the Terms and Conditions at https://otdzen.app/terms-and-conditions.

The current SMS opt-in language is: "${smsOptInCopy}"

OTDZEN records the consent event, including the submitted number, timestamp, source page, and the consent-language version presented at opt-in. OTDZEN does not treat a phone number alone as SMS consent.

C. Communications with dealerships

If you authorize OTDZEN to assist with an active request, OTDZEN may facilitate or document communications with dealerships through digital channels such as email, webforms, webchat, or opt-in SMS where supported. These communications may be logged, summarized, parsed, stored, and used to operate the service, improve workflows, preserve audit trails, and enforce approval rules.

6. Fees, Billing, Cancellations, and Refunds

Deal Check Pass and Closing Shield Only are available as one-time public purchases through Stripe Checkout. Autopilot Buy is purchased through a dedicated Texas pilot activation checkout gated on recorded launch reviews. OTDZEN does not offer a public subscription checkout.

Current founding launch packages are one-time offers for a specific vehicle workflow, and no subscription is required unless a separate offer clearly says otherwise. Pricing, billing cadence, and service-specific terms are disclosed on the order page, Stripe Checkout page, or product interface before purchase.

When you purchase a paid feature through an approved checkout, you authorize OTDZEN and its payment processors to charge the amounts you agree to pay, plus applicable taxes and fees.

Unless otherwise required by law or expressly stated on the order page:
- per-vehicle or one-time workflow fees are refundable before OTDZEN materially begins work on the specific paid request;
- once material work begins on a per-vehicle workflow, those fees are generally non-refundable; and
- billing errors, duplicate charges, or service-side technical failures may be reviewed for a full or partial refund or service credit at OTDZEN's discretion.

If OTDZEN later offers a recurring subscription, the applicable order page will state the renewal cadence, cancellation terms, and refund rules before purchase.

Refund Policy

Unless a different offer, order page, or plan term says otherwise, the following refund rules apply:
- a one-time or per-vehicle service fee is fully refundable if you cancel before OTDZEN materially begins work on the specific paid request;
- for refund purposes, material work begins when OTDZEN starts dealer outreach, sends request-specific communications, performs request-specific quote analysis, or otherwise begins the paid negotiation workflow for that request;
- if you cancel after material work has begun, the applicable one-time or per-vehicle fee is generally non-refundable;
- if OTDZEN charges you in error, duplicates a charge, or a service-side technical failure prevents material access to a paid feature, contact quotes@otdzen.com and OTDZEN may issue a full or partial refund or service credit as appropriate; and
- nothing in this section limits any non-waivable rights you may have under applicable law.

We may change fees or billing terms prospectively by updating the applicable pricing or providing notice where required.

7. User Content and License

You retain ownership of the content, files, messages, images, worksheets, emails, and other materials you submit to OTDZEN ("User Content"), subject to the rights you grant in these Terms.

You grant OTDZEN a non-exclusive, worldwide, royalty-free license to host, store, reproduce, process, transmit, analyze, adapt, display, and use User Content as reasonably necessary to:
- provide and improve the service;
- analyze quotes and paperwork;
- facilitate or document communications;
- enforce approval rules;
- maintain security and audit records;
- troubleshoot, support, and test the service; and
- comply with legal obligations.

You represent that you have the rights needed to submit User Content and to authorize OTDZEN to use it as described in these Terms.

8. Acceptable Use

You agree not to:
- use OTDZEN for unlawful, fraudulent, deceptive, abusive, or harassing purposes;
- impersonate another person or misrepresent your identity, authority, or intent;
- submit false, infringing, or unauthorized content;
- interfere with or disrupt the service or its security;
- attempt to reverse engineer, scrape, or extract source code or models except as permitted by law;
- use the service to spam dealerships or third parties outside the intended workflow;
- bypass approval gates or technical safeguards; or
- use OTDZEN in violation of dealership site terms, carrier rules, or applicable communications law.

We may investigate, suspend, limit, or terminate access for violations of this section.

9. Third-Party Services and Dealership Interactions

OTDZEN relies on and interacts with third-party services and independent businesses, including dealerships, communications providers, hosting providers, analytics tools, payment processors, and infrastructure vendors. OTDZEN is not responsible for the acts, omissions, content, pricing, inventory, policies, or systems of those third parties.

Any transaction between you and a dealership, lender, insurer, payment processor, or other third party is between you and that third party unless OTDZEN expressly states otherwise in writing.

10. Intellectual Property

OTDZEN and its licensors own all rights, title, and interest in the OTDZEN service, software, design, branding, content (excluding User Content), text, graphics, workflows, and related intellectual property. Subject to your compliance with these Terms, OTDZEN grants you a limited, revocable, non-exclusive, non-transferable right to use the service for its intended purpose.

You may not copy, modify, distribute, sell, sublicense, or create derivative works from OTDZEN except as expressly permitted by us in writing or by applicable law.

11. Disclaimers

OTDZEN is provided on an "as is" and "as available" basis to the fullest extent permitted by law. OTDZEN disclaims all warranties, whether express, implied, statutory, or otherwise, including implied warranties of merchantability, fitness for a particular purpose, title, non-infringement, quiet enjoyment, and any warranties arising out of course of dealing or usage of trade.

Without limiting the foregoing, OTDZEN does not warrant that:
- the service will be uninterrupted, error-free, or secure;
- quotes, parsing outputs, rankings, or recommendations will be complete, accurate, or current;
- dealership communications will succeed or be honored; or
- the service will meet your expectations or achieve any specific savings or transaction outcome.

Some jurisdictions do not allow certain disclaimers, so parts of this section may not apply to you.

12. Limitation of Liability

To the fullest extent permitted by law, OTDZEN LLC and its officers, managers, employees, contractors, affiliates, and service providers will not be liable for any indirect, incidental, special, consequential, exemplary, or punitive damages, or for any loss of profits, revenue, goodwill, data, business opportunity, or other intangible losses, arising out of or related to your use of or inability to use OTDZEN.

To the fullest extent permitted by law, OTDZEN's total liability for all claims arising out of or relating to the service or these Terms will not exceed the greater of:
- the amount you paid to OTDZEN for the specific paid service giving rise to the claim during the 12 months before the event giving rise to liability; or
- $100.

Nothing in these Terms limits liability that cannot be limited under applicable law.

13. Indemnity

To the fullest extent permitted by law, you agree to defend, indemnify, and hold harmless OTDZEN LLC and its officers, managers, employees, contractors, affiliates, and service providers from and against claims, damages, liabilities, judgments, losses, costs, and expenses, including reasonable attorneys' fees, arising out of or related to:
- your use of OTDZEN;
- your User Content;
- your violation of these Terms;
- your violation of applicable law; or
- your dealings with dealerships or other third parties.

14. Termination

You may stop using OTDZEN at any time. We may suspend or terminate your access at any time if we reasonably believe:
- you violated these Terms;
- your use creates risk or legal exposure for OTDZEN or others;
- continued service is impracticable, unlawful, or harmful; or
- we are discontinuing the relevant service.

Sections that by their nature should survive termination will survive, including provisions regarding fees owed, intellectual property, disclaimers, limitations of liability, indemnity, dispute resolution, and our rights to maintain business and compliance records.

15. Governing Law and Dispute Resolution

These Terms are governed by the laws of Texas, without regard to conflict-of-law principles, except to the extent superseded by applicable federal law.

Before filing a claim, you agree to contact OTDZEN at quotes@otdzen.com and give us a reasonable opportunity to try to resolve the dispute informally. If a dispute cannot be resolved informally, either party may bring the dispute in the courts described below. Nothing in these Terms prevents either party from seeking eligible relief in small claims court.

Unless otherwise required by law or set forth in the final dispute provision, you and OTDZEN agree that any dispute arising out of or relating to these Terms or the service will be brought in the state or federal courts located in Dallas County, Texas, and each party consents to personal jurisdiction and venue there.

16. Changes to These Terms

We may update these Terms from time to time. If we make material changes, we will update the Effective Date above and may provide additional notice where appropriate. Your continued use of OTDZEN after updated Terms become effective means the updated Terms apply going forward.

17. Contact Information

OTDZEN LLC
539 W. Commerce St #3769
Dallas, TX 75208
Email: quotes@otdzen.com

If you have questions about these Terms, contact quotes@otdzen.com.`,
};
