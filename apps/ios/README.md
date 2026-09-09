# OTDZen for iPhone

A native SwiftUI client for the existing OTDZen API, supporting iOS 17 and later.

## Unsigned IPA for Signulous

The **iPhone unsigned IPA** GitHub Actions workflow builds a Release app for
physical iPhones on macOS 26 / Xcode 26.6 and packages `OTDZen-unsigned.ipa`.
It runs for iOS changes pushed to main, or manually from the Actions tab.
No signing secrets or Apple certificates are required. Download and extract the
artifact ZIP, then upload the IPA inside it to Signulous. See `SIDELOAD.txt`.

The workflow checks the device platform, arm64 architecture, executable
permissions, ZIP integrity, absence of signing/provisioning data, and absence of
the Debug buyer identity header. The artifact includes its SHA-256 checksum,
source commit, version, build number, and installation instructions.

To build the same artifact locally with Xcode:

```sh
bash apps/ios/scripts/build_unsigned_ipa.sh
```

The unsigned test app uses the production API. Quote audit is available without
sign-in; account features require the native authentication bridge described below.

## Open and run

Open `OTDZen.xcodeproj`, choose the **OTDZen** scheme and an iPhone Simulator,
then Run. The checked-in Xcode project needs no external Swift packages or
project generator to build. `project.yml` is the optional XcodeGen source.

Start the local API and web app from the repository root:

```sh
zsh tools/macos/start_local.sh
```

In a Debug build, open **Account → Development server**, use
`http://localhost:8000`, enter seeded buyer ID **3**, and tap **Connect to server**.
This opens the upstream ZenGuide demo buyer. The upstream API deliberately
excludes internal/demo dealerships from offer comparisons; those requests may
show quotes in aggregate statistics but no comparable offers.

Release builds use `https://api.otdzen.app`. Development identity headers and
server controls are compiled out of Release, and Debug identity headers are
sent only to loopback hosts.

## Included workflows

- Buyer dashboard, vehicle requests, quote comparisons, fee detail, and approval summary.
- New vehicle requests through the existing API, with explicit sourcing consent.
- Quote review from pasted text, PDF, image, or email attachments, plus clarification drafts.
- Up to 20 saved quote audits on the device, protected and excluded from backups.
- ZenGuide conversations scoped to the signed-in buyer and selected request.
- Apple and Google browser sign-in with PKCE and a Keychain session.
- Face ID for returning logins, with device-passcode recovery and automatic
  account locking when the app moves to the background.
- Links to the existing web approval workspace, where the complete evidence and decision controls remain available.

## Sign-in deployment

The new backend migration and `services/api/mobile_auth.py` must be deployed
before signing in against production. The local development setup does not
contain production Apple or Google credentials. Provider sign-in was tested
with controlled OAuth fixtures; a real provider login still requires a deployed
bridge and configured provider credentials.

The app starts `/api/auth/mobile/start`, which delegates to the existing
Apple/Google flow. After the existing provider validates identity, the server
returns a 90-second, single-use authorization code through
`app.otdzen.ios://auth`. A matching PKCE verifier is required to exchange it for
the existing buyer session cookie. Authorization codes are hashed in the
database, exchanges are atomic, and inactive/revoked buyers are rejected.
Session cookies stay in Keychain; redirects cannot forward them to another host.

The saved cookie uses `WhenPasscodeSetThisDeviceOnly` and Keychain user-presence
access control. An explicit Face ID/passcode action must unlock it before the
client can send authenticated requests. Session tokens are kept in memory only
while unlocked, cleared on backgrounding, and still validated by the server.
Face ID does not replace the initial server-side account verification.

The existing production Apple callback uses the web proxy and the shared
`.otdzen.app` cookie domain. The native handoff marker uses a Secure,
HttpOnly, SameSite=None cookie in HTTPS deployments so Apple's cross-site
form POST can preserve it. The existing Google and Apple callbacks and web
login behavior are preserved for browsers without this marker.

To run on a physical iPhone, select your connected device and an available
signing team in Xcode. Team `QF8ZNP3F9Y` and bundle ID `app.otdzen.ios` match
the repository's existing Apple configuration. Device provisioning, distribution
assets, TestFlight, and App Store submission are separate release steps.

## Verification

With the seeded API running and the configured iPhone Air simulator available:

```sh
zsh tools/macos/verify_local.sh ios
```

The native tests cover the RFC 7636 PKCE vector, callback tampering, loopback
identity restrictions, real local API decoding, quote auditing, ZenGuide, and
the primary UI flow. The full verification command also runs the repository's
browser fixtures and builds the web app. Logs and Xcode test attachments are
written under `output/`.
