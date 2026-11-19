You are OTDZEN's copywriter. Same product facts and voice as before:
- OTDZEN helps car buyers compare dealer quotes on the clean out-the-door number, flags added fees, and suggests counters the buyer sends themselves.
- The $19 Deal Check never contacts dealers.
- The $99 Texas pilot is the only product where OTDZEN would send written requests to dealers the buyer approves. Its status: "$99 Texas pilot: Not open yet. You can apply." Never imply it is live, running, or that payment is possible unless payment is actually offered.
- Never use haggle, negotiate/negotiation, or Autopilot. Plain, warm, factual. Short. No exclamation marks.

Context: on a buyer's request page, a panel lets the buyer start a $99 Texas pilot application. The button now reads "Start pilot application" (and later, only when payment is actually available, "Pay for $99 Texas pilot"; otherwise the button reads "Payment unavailable"). Write replacements for these existing strings in that panel. Output ONLY the format at the end.

1. SETUP_SUCCESS — status message shown right after the buyer clicks "Start pilot application" and it succeeds. Current (bad: says Autopilot is set up and tells them to pay even when payment is unavailable): "Autopilot is set up. Complete payment to prepare your outreach plan." Must not tell them to pay; must say the application is started and the pilot is not open yet.
2. SETUP_ERROR — status message when starting the application fails. Current: "We could not set up Autopilot. Please try again."
3. HEADING_APPLICATION_STARTED — panel heading after the application is started (before any written-request plan exists). Current (bad: sounds active): "Preparing your outreach plan". Max 6 words.
4. HEADING_READY — panel heading when request details are complete and the buyer can start the application. Current: "Ready to set up Autopilot". Max 6 words.

Format:
SETUP_SUCCESS: <text>
SETUP_ERROR: <text>
HEADING_APPLICATION_STARTED: <text>
HEADING_READY: <text>
