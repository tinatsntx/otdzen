import SwiftUI

struct AccountView: View {
    @Environment(AppStore.self) private var store
    @State private var address = ""
    @State private var demoID = ""
    @State private var error: String?
    @State private var saving = false
    var body: some View {
        Form {
            if let buyer = store.buyer {
                Section("Your account") {
                    LabeledContent("Name", value: buyer.legalName)
                    LabeledContent("Email", value: buyer.email)
                    LabeledContent("Home state", value: buyer.homeState ?? "Not set")
                    if store.hasSavedSession {
                        Label("Face ID login is ready", systemImage: "faceid")
                        Button("Lock account") { store.lockForBackground() }
                    }
                    Button("Sign out", role: .destructive) { Task { await store.signOut() } }
                }
            } else {
                Section {
                    if store.hasSavedSession {
                        Button("Log in with Face ID") { Task { await store.unlockWithFaceID() } }.disabled(store.isUnlocking)
                    }
                    Button("Sign in to your workspace") { store.selectedTab = 0 }
                }
            }
            Section("OTDZen") {
                Link("Full buying workspace", destination: store.api.configuration.workspaceURL.appendingPathComponent("app"))
                Link("Trust center", destination: URL(string: "https://otdzen.app/trust")!)
                Link("Privacy policy", destination: URL(string: "https://otdzen.app/privacy-policy")!)
                Link("Terms and conditions", destination: URL(string: "https://otdzen.app/terms-and-conditions")!)
                LabeledContent("Version", value: Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "Unknown")
            }
            #if DEBUG
            Section {
                TextField("API server", text: $address).textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL).accessibilityIdentifier("apiAddress")
                TextField("Seeded buyer ID (optional)", text: $demoID).keyboardType(.numberPad).accessibilityIdentifier("demoBuyerID")
                Button(saving ? "Connecting…" : "Connect to server") {
                    saving = true
                    Task {
                        do { try await store.configure(address: address, demoBuyerID: Int(demoID)); error = store.error }
                        catch { self.error = error.localizedDescription }
                        saving = false
                    }
                }.disabled(saving).accessibilityIdentifier("connectServer")
            } header: { Text("Development server") } footer: {
                Text("Use localhost:8000 in Simulator. Seeded buyer access works only on loopback in Debug builds. The release app uses secure sign-in.")
            }
            #endif
            if let error { Section { Text(error).foregroundStyle(.red) } }
            if let error = store.error { Section { Text(error).foregroundStyle(.secondary) } }
        }.navigationTitle("Account")
            .onAppear { address = store.api.configuration.baseURL.absoluteString; demoID = store.api.configuration.demoBuyerID.map(String.init) ?? "" }
    }
}

struct NewRequestView: View {
    @Environment(AppStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var make = ""
    @State private var model = ""
    @State private var trim = ""
    @State private var year = "2026"
    @State private var target = ""
    @State private var walkAway = ""
    @State private var msrp = ""
    @State private var state = "TX"
    @State private var city = ""
    @State private var finance = "undecided"
    @State private var radius = 100
    @State private var consent = false
    @State private var saving = false
    @State private var error: String?
    var valid: Bool {
        guard let targetValue = Double(target), let maximum = Double(walkAway), let msrpValue = Double(msrp),
              targetValue.isFinite, maximum.isFinite, msrpValue.isFinite,
              targetValue > 0, msrpValue > 0, maximum >= targetValue else { return false }
        return !make.trimmingCharacters(in: .whitespaces).isEmpty && !model.trimmingCharacters(in: .whitespaces).isEmpty && !trim.trimmingCharacters(in: .whitespaces).isEmpty && state.count == 2 && consent
    }
    var body: some View {
        Form {
            Section("Your new car") {
                TextField("Make", text: $make)
                TextField("Model", text: $model)
                TextField("Trim", text: $trim)
                TextField("Model year", text: $year).keyboardType(.numberPad)
            }
            Section {
                TextField("Target OTD ($)", text: $target).keyboardType(.decimalPad)
                TextField("Walk-away OTD ($)", text: $walkAway).keyboardType(.decimalPad)
                TextField("MSRP cap ($)", text: $msrp).keyboardType(.decimalPad)
                Picker("Payment", selection: $finance) { ForEach(["undecided", "cash", "finance", "lease"], id: \.self) { Text($0.readable).tag($0) } }
            } header: { Text("Your price boundaries") } footer: { Text("Your walk-away price must be at least your target price. OTD means the full out-the-door total.") }
            Section("Search area") {
                TextField("City", text: $city)
                TextField("State (2-letter code)", text: $state).textInputAutocapitalization(.characters)
                Stepper("Within \(radius) miles", value: $radius, in: 25...1000, step: 25)
            }
            Section {
                Toggle("Start a vehicle quote request", isOn: $consent)
            } footer: { Text("Creating a request starts OTDZen’s existing sourcing workflow, which may contact dealers under your account’s current policies. Payments and protected commitments still require separate approvals.") }
            if let error { Section { Text(error).foregroundStyle(.red) } }
            Section { Button(saving ? "Creating…" : "Create workspace") { Task { await create() } }.disabled(!valid || saving) }
        }.navigationTitle("New request").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.disabled(saving) } }
            .interactiveDismissDisabled(saving)
    }
    private func create() async {
        guard valid, !saving else { return }
        saving = true; error = nil
        defer { saving = false }
        do {
            let _: [String: JSONValue] = try await store.api.send("api/vehicle-requests", method: "POST", json: [
                "make": make, "model": model, "trim": trim, "year_range": year, "target_otd": Double(target)!,
                "walk_away_otd": Double(walkAway)!, "msrp_cap": Double(msrp)!, "purchase_state": state.uppercased(),
                "search_city": city, "finance_mode": finance, "radius_miles": radius, "sms_opt_in": false,
            ])
            await store.refresh(); dismiss()
        } catch { self.error = error.localizedDescription }
    }
}
