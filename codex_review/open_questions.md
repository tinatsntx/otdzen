# OTDZEN Open Questions

## Product Strategy

1. Is the intended flagship wedge still “AI negotiator,” or should the public front door become “instant quote teardown” first and negotiation second?
2. Should buyers be able to use quote teardown before account creation, or is light identity capture required for business/legal reasons?
3. Is OTDZEN meant to stop at negotiated quote protection, or explicitly continue through signing and F&I review?

## Trust / Workflow Boundaries

4. What approval boundary should exist for final paperwork changes if Closing Shield is built?
5. Should OTDZEN ever send dealer-facing offers or counters automatically without a buyer approval checkpoint?
6. What level of public explanation should be given about AI autonomy vs human/operator review?

## Dealer Operations

7. Which dealer-site chat vendors matter most right now by volume? The webchat runner will improve fastest if the team ranks the top vendor families explicitly.
8. Should SMS after failed website chat be a general default, or only for stores with verified local/mobile sales numbers?
9. What is the desired escalation path when website chat and SMS both fail but the dealer is strategically important?

## Data / Moat

10. Does the team want a buyer-visible dealer reputation layer, an internal-only truth layer, or both?
11. What dealer behavior facts are legally/product-wise safe to surface directly to buyers?
12. Should dealer memory be scoped at rooftop, store group, metro, franchise, or all of the above?

## Infra / Deployment

13. When will `otdzen.com` and `api.otdzen.com` become fully live? The repo still assumes those domains for several flows, but current reachable production is `.app`.
14. Is artifact storage intended to remain database-backed, or should it move to object storage before volume rises?
15. Is CI intentionally absent, or simply not yet set up?

## Business Model

16. Are the current membership tiers in `services/billing/membership.py` temporary placeholders, or should they evolve into real paid entitlements soon?
17. What event/outcome metrics matter most for pricing and growth: request creation, quote upload, quotes normalized, dollars saved, signed deals, or dealer response rate?

## UX

18. Which user should be optimized first: self-serve retail buyer, high-trust concierge buyer, or internal operator-assisted workflow?
19. Should the compare board stay request-scoped by default forever, or should there be a distinct “portfolio” layer for multiple concurrent vehicles?
20. What buyer-facing proof would most increase trust right now: saved-money case studies, trust center, masked-contact explainer, or final-paperwork protection messaging?
