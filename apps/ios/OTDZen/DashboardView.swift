import SwiftUI

struct DashboardView: View {
    @Environment(AppStore.self) private var store
    @State private var newRequest = false
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                HStack(spacing: 4) {
                    Text("OTD").foregroundStyle(.primary) + Text("ZEN").foregroundStyle(ZenTheme.teal)
                    Spacer()
                    if store.api.configuration.demoBuyerID != nil { StatusPill(text: "Local demo") }
                }.font(.headline.weight(.black)).tracking(2)
                if store.buyer != nil {
                    Text("Your next car.\nA clearer deal.").font(.largeTitle.weight(.bold))
                    Text("Every offer, fee, and next step in one place.").foregroundStyle(.secondary)
                    if let error = store.error { ErrorCard(message: error) { Task { await store.refresh() } } }
                    if let stats = store.stats {
                        ZenCard {
                            HStack {
                                Metric(label: "Requests", value: String(stats.activeRequests))
                                Metric(label: "Quotes", value: String(stats.quotesReceived))
                                Metric(label: "Approvals", value: String(stats.pendingApprovals))
                            }
                        }
                    }
                    HStack {
                        Eyebrow(text: "Your buying workspace")
                        Spacer()
                        Button { newRequest = true } label: { Image(systemName: "plus.circle.fill").font(.title2) }
                            .accessibilityLabel("New vehicle request")
                    }
                    if store.requests.isEmpty && !store.loading {
                        ContentUnavailableView("Start your next car search", systemImage: "car.side", description: Text("Create a request with your vehicle and target out-the-door price."))
                        Button("Create a request") { newRequest = true }.buttonStyle(PrimaryButton())
                    }
                    ForEach(store.requests) { request in
                        NavigationLink { RequestDetailView(request: request) } label: { RequestCard(request: request) }.buttonStyle(.plain)
                    }
                    Button { store.selectedTab = 1 } label: { Label("Check a dealer quote", systemImage: "doc.text.magnifyingglass") }.buttonStyle(PrimaryButton())
                    if !store.approvals.isEmpty {
                        NavigationLink { ApprovalsView() } label: {
                            ZenCard {
                                Label("Your approval center", systemImage: "checkmark.shield").font(.headline)
                                Text("Review the steps that need your attention.").font(.subheadline).foregroundStyle(.secondary)
                            }
                        }.buttonStyle(.plain)
                    }
                } else {
                    WelcomeView()
                    if let error = store.error { ErrorCard(message: error) { Task { await store.refresh() } } }
                }
                if store.loading { ProgressView("Updating your workspace…").frame(maxWidth: .infinity) }
            }.padding(20)
        }
        .background(ZenTheme.background).toolbar(.hidden, for: .navigationBar)
        .refreshable { await store.refresh() }
        .sheet(isPresented: $newRequest) { NavigationStack { NewRequestView() } }
    }
}

struct WelcomeView: View {
    @Environment(AppStore.self) private var store
    @Environment(\.colorScheme) private var colorScheme
    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            Image(systemName: "car.side.hill.up.fill").font(.system(size: 70)).foregroundStyle(ZenTheme.teal).padding(.vertical, 20).accessibilityHidden(true)
            Text("A better deal\nstarts with clarity.").font(.largeTitle.weight(.bold))
            Text("Understand your quote. Compare the full price. Keep the next move in your hands.").font(.title3).foregroundStyle(.secondary)
            Button { store.selectedTab = 1 } label: { Label("Audit my quote", systemImage: "doc.text.magnifyingglass") }.buttonStyle(PrimaryButton())
            Text("YOUR BUYING WORKSPACE").font(.caption.weight(.bold)).tracking(1.5).foregroundStyle(.secondary)
            if store.hasSavedSession {
                Button { Task { await store.unlockWithFaceID() } } label: {
                    Label(store.isUnlocking ? "Unlocking…" : "Log in with Face ID", systemImage: "faceid")
                }.buttonStyle(PrimaryButton()).disabled(store.isUnlocking || store.isSigningIn).accessibilityIdentifier("faceIDLogin")
                Text("Use Face ID or your device passcode to unlock your saved account.").font(.footnote).foregroundStyle(.secondary)
            } else {
                Label("Face ID for your next login", systemImage: "faceid").font(.headline).foregroundStyle(ZenTheme.teal)
                Text("Connect your account once below. Then unlock it with Face ID when you return.").font(.footnote).foregroundStyle(.secondary)
            }
            VStack(spacing: 12) {
                Button { login("apple") } label: {
                    Label("Continue with Apple", systemImage: "apple.logo")
                        .font(.headline).frame(maxWidth: .infinity).padding(.vertical, 16)
                        .foregroundStyle(colorScheme == .dark ? Color.black : Color.white)
                        .background(colorScheme == .dark ? Color.white : Color.black, in: RoundedRectangle(cornerRadius: 16))
                }.buttonStyle(.plain).accessibilityIdentifier("appleSignIn")
                Button { login("google") } label: { Text("Continue with Google").frame(maxWidth: .infinity).padding(12) }.buttonStyle(.bordered).accessibilityIdentifier("googleSignIn")
            }.disabled(store.isSigningIn || store.isUnlocking)
            if store.isSigningIn { ProgressView("Waiting for sign-in…") }
            Text("Secure sign-in opens in your browser.").font(.footnote).foregroundStyle(.secondary)
        }
    }
    private func login(_ provider: String) {
        Task { await store.signIn(provider) }
    }
}

struct RequestCard: View {
    let request: VehicleRequest
    var body: some View {
        ZenCard {
            HStack { StatusPill(text: request.status); Spacer(); Image(systemName: "arrow.up.right").foregroundStyle(.secondary) }
            Text(request.title).font(.title2.weight(.bold))
            Text(request.trim).foregroundStyle(.secondary)
            HStack {
                Metric(label: "Best clean OTD", value: Money.format(request.bestCleanOtd))
                Metric(label: "Your target", value: Money.format(request.targetOtd))
            }
            Divider()
            Label("\(request.searchArea) · \(request.radiusMiles) mi", systemImage: "location").font(.footnote).foregroundStyle(.secondary)
        }
    }
}

struct RequestDetailView: View {
    @Environment(AppStore.self) private var store
    let request: VehicleRequest
    @State private var quotes: [Quote] = []
    @State private var error: String?
    @State private var loading = false
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                RequestCard(request: request)
                ZenCard {
                    Eyebrow(text: "Your boundaries")
                    LabeledContent("Walk-away price", value: Money.format(request.walkAwayOtd))
                    LabeledContent("Payment preference", value: request.financeMode.readable)
                    LabeledContent("Dealer conversations", value: String(request.dealersContacted))
                }
                HStack { Eyebrow(text: "Compare offers"); Spacer(); Text("\(quotes.count) quotes").font(.caption).foregroundStyle(.secondary) }
                Text("Clean OTD removes flagged fees for comparison. Ask the dealer to confirm a revised total.").font(.footnote).foregroundStyle(.secondary)
                if let error { ErrorCard(message: error) { Task { await load() } } }
                if loading { ProgressView("Loading quotes…") }
                if quotes.isEmpty && !loading && error == nil { ContentUnavailableView("No quotes yet", systemImage: "doc.text", description: Text("Offers will appear here when added to this request.")) }
                ForEach(quotes.sorted { $0.cleanOtd < $1.cleanOtd }) { quote in
                    NavigationLink { QuoteDetailView(quote: quote) } label: {
                        ZenCard {
                            HStack { Text(quote.dealerName).font(.headline); Spacer(); Image(systemName: "chevron.right").font(.caption) }
                            Text(Money.format(quote.cleanOtd)).font(.largeTitle.weight(.bold)).foregroundStyle(ZenTheme.teal)
                            Text("Clean OTD · quoted \(Money.format(quote.quotedOtd))").font(.footnote).foregroundStyle(.secondary)
                            if quote.suspiciousFeesTotal > 0 { Label("\(Money.format(quote.suspiciousFeesTotal)) in flagged fees", systemImage: "exclamationmark.circle").font(.footnote).foregroundStyle(.orange) }
                        }
                    }.buttonStyle(.plain)
                }
                NavigationLink { GuideView(requestID: request.id) } label: { Label("Ask ZenGuide about this request", systemImage: "sparkles") }.buttonStyle(PrimaryButton())
            }.padding(20)
        }.background(ZenTheme.background).navigationTitle("Your request").navigationBarTitleDisplayMode(.inline)
            .task { await load() }.refreshable { await load() }
    }
    private func load() async {
        loading = true; error = nil
        defer { loading = false }
        do { quotes = try await store.api.send("api/vehicle-requests/\(request.id)/compare-table") }
        catch { self.error = error.localizedDescription }
    }
}

struct QuoteDetailView: View {
    let quote: Quote
    var body: some View {
        List {
            Section("Price breakdown") {
                LabeledContent("Quoted OTD", value: Money.format(quote.quotedOtd))
                LabeledContent("Clean OTD", value: Money.format(quote.cleanOtd))
                LabeledContent("Flagged fees", value: Money.format(quote.suspiciousFeesTotal))
                LabeledContent("Parse confidence", value: quote.parseConfidence.formatted(.percent.precision(.fractionLength(0))))
                LabeledContent("Quote status", value: quote.quoteStatus.readable)
            }
            Section("Fees to clarify") {
                if quote.suspiciousFeeLines.isEmpty { Text("No flagged fee lines in this quote.") }
                ForEach(Array(quote.suspiciousFeeLines.enumerated()), id: \.offset) { _, fee in LabeledContent(fee.label, value: Money.format(fee.amount)) }
            }
        }.navigationTitle(quote.dealerName).navigationBarTitleDisplayMode(.inline)
    }
}

struct ApprovalsView: View {
    @Environment(AppStore.self) private var store
    var body: some View {
        List {
            Section { Text("Approve or reject pending requests here. Open the full workspace to review all evidence before deciding.").font(.subheadline).foregroundStyle(.secondary) }
            ForEach(store.approvals) { approval in
                VStack(alignment: .leading, spacing: 8) {
                    HStack { Text(approval.gateType.readable).font(.headline); Spacer(); StatusPill(text: approval.status) }
                    Text(approval.summary)
                    if approval.status == "pending" {
                        HStack(spacing: 12) {
                            Button(role: .destructive) {
                                Task { await store.resolveApproval(approval, action: "reject") }
                            } label: { Label("Reject", systemImage: "xmark") }
                                .buttonStyle(.bordered)
                            Button {
                                Task { await store.resolveApproval(approval, action: "approve") }
                            } label: { Label("Approve", systemImage: "checkmark") }
                                .buttonStyle(.borderedProminent)
                        }.padding(.top, 4)
                    }
                }.padding(.vertical, 8)
            }
            Link("Open approval workspace", destination: store.api.configuration.workspaceURL.appendingPathComponent("app/approvals"))
        }.navigationTitle("Approvals")
    }
}
