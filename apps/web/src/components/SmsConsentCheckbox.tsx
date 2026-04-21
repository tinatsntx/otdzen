import type React from "react";

import {
  PRIVACY_POLICY_URL,
  SMS_OPT_IN_TEXT,
  SMS_OPT_IN_TEXT_VERSION,
  TERMS_AND_CONDITIONS_URL,
} from "@/lib/sms-consent";

type SmsConsentCheckboxProps = {
  id: string;
  checked?: boolean;
  onChange?: (event: React.ChangeEvent<HTMLInputElement>) => void;
  includeHiddenEvidenceFields?: boolean;
  sourcePath?: string;
};

export default function SmsConsentCheckbox({
  id,
  checked,
  onChange,
  includeHiddenEvidenceFields = false,
  sourcePath,
}: SmsConsentCheckboxProps) {
  const checkboxProps =
    checked === undefined
      ? {}
      : {
          checked,
          onChange,
        };

  return (
    <div className="rounded-[1.25rem] border border-[rgba(18,181,203,0.22)] bg-[rgba(234,246,248,0.7)] px-4 py-3">
      <label htmlFor={id} className="flex items-start gap-3">
        <input
          {...checkboxProps}
          id={id}
          name="sms_opt_in"
          type="checkbox"
          value="true"
          className="mt-1 h-5 w-5 shrink-0 rounded border-[var(--border-soft)] text-[var(--brand-teal)] focus:ring-[var(--brand-teal)]"
        />
        <span className="text-sm leading-6 text-[var(--brand-navy)]">
          {SMS_OPT_IN_TEXT.slice(0, SMS_OPT_IN_TEXT.indexOf("Privacy Policy"))}
          <a
            href={PRIVACY_POLICY_URL}
            className="font-semibold text-[var(--brand-teal)] underline-offset-4 hover:underline"
          >
            Privacy Policy
          </a>
          {" and "}
          <a
            href={TERMS_AND_CONDITIONS_URL}
            className="font-semibold text-[var(--brand-teal)] underline-offset-4 hover:underline"
          >
            Terms and Conditions
          </a>
          .
        </span>
      </label>
      {includeHiddenEvidenceFields ? (
        <>
          <input type="hidden" name="sms_opt_in_text_version" value={SMS_OPT_IN_TEXT_VERSION} />
          {sourcePath ? <input type="hidden" name="sms_opt_in_source_path" value={sourcePath} /> : null}
        </>
      ) : null}
    </div>
  );
}
