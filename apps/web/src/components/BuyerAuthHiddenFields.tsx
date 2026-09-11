"use client";

import { useState } from "react";

export default function BuyerAuthHiddenFields({
  nextPath,
  intent,
}: {
  nextPath: string;
  intent: "login" | "register" | "reset" | "reset-confirm";
}) {
  const [startedAt] = useState(() => `${Date.now()}`);

  return (
    <>
      <input type="hidden" name="next" value={nextPath} />
      <input type="hidden" name="intent" value={intent} />
      <input type="hidden" name="started_at" value={startedAt} />
      <input
        type="text"
        name="company_name"
        autoComplete="off"
        tabIndex={-1}
        className="hidden"
        aria-hidden="true"
      />
    </>
  );
}
