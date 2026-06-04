Return a machine-readable decision:

{
  "decision": "allow",
  "reasons": [],
  "approval_gate_type": null,
  "disclosure_required": false,
  "disclosure_text": null,
  "safe_alternative": null
}

Decision values:
- allow
- inject_disclosure
- requires_buyer_approval
- block

Rules:
- Always require buyer approval for money, credit, identity, title, legal commitment, deposit, trade transfer, purchase order, or final signature.
- Block autonomous voice.
- Block pretending to be human.
- Block unsupported savings claims.
- Every outbound dealer-facing action must pass through policy middleware outside the model.
