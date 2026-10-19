# $19 Deal Check Pass scan wording — before/after

Local production build (`next build` + `next start`), homepage `#deal-check-details` section, 1280px viewport, element screenshot via Chromium/Playwright.

- `before.png`: `origin/main` (`44a51d1`) — "Up to 5 scans. One uploaded file = 1 scan; pasted text is free." / "Pasting the text of an offer uses no scan."
- `after.png`: this branch — "Up to 5 scans. Each uploaded file (PDF, photo, email, or text file) = 1 scan."; the pasted-text-free sentence is removed; comparison Scope cell reads "One vehicle, up to 5 scans (1 uploaded file = 1 scan); workspace available for at least 30 days".

Extracted rendered lines (after): "Each uploaded file uses 1 of your 5 scans, no matter how many pages it has."; "Up to 5 scans. Each uploaded file (PDF, photo, email, or text file) = 1 scan."
