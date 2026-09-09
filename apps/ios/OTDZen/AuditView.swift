import SwiftUI
import UniformTypeIdentifiers

struct AuditView: View {
    @Environment(AppStore.self) private var store
    @State private var text = ""
    @State private var file: URL?
    @State private var selectingFile = false
    @State private var working = false
    @State private var result: QuoteAudit?
    @State private var error: String?
    @State private var history: [QuoteAudit] = []
    @FocusState private var editing: Bool
    private let historyURL = URL.documentsDirectory.appendingPathComponent("quote-audits.json")

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Eyebrow(text: "Know the full price")
                Text("What’s really\nin your quote?").font(.largeTitle.weight(.bold))
                Text("Paste a dealer quote or attach a document. OTDZen breaks down the total and highlights fees to clarify.").foregroundStyle(.secondary)
                ZenCard {
                    Text("Your dealer quote").font(.headline)
                    TextEditor(text: $text).frame(minHeight: 160).scrollContentBackground(.hidden).focused($editing)
                        .accessibilityLabel("Dealer quote text").accessibilityIdentifier("quoteText")
                        .overlay(alignment: .topLeading) {
                            if text.isEmpty { Text("Paste the itemized quote here…").foregroundStyle(.tertiary).padding(.top, 8).padding(.leading, 5).allowsHitTesting(false) }
                        }
                    Divider()
                    Button { selectingFile = true } label: { Label(file?.lastPathComponent ?? "Attach PDF, image, or email", systemImage: "paperclip") }
                    if file != nil { Button("Remove attachment", role: .destructive) { file = nil } }
                }
                Button { Task { await audit() } } label: {
                    HStack { if working { ProgressView().tint(.white) }; Text(working ? "Reviewing quote…" : "Review my quote") }
                }.buttonStyle(PrimaryButton()).disabled(working || (text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && file == nil)).accessibilityIdentifier("reviewQuote")
                Text("Your quote is uploaded to OTDZen for review. No message is sent to a dealer.").font(.footnote).foregroundStyle(.secondary)
                if let error { ErrorCard(message: error) }
                if let result { AuditResultView(audit: result) }
                if !history.isEmpty {
                    Eyebrow(text: "Saved on this iPhone")
                    ForEach(Array(history.enumerated()), id: \.offset) { _, audit in
                        NavigationLink { ScrollView { AuditResultView(audit: audit).padding(20) }.background(ZenTheme.background).navigationTitle("Saved audit") } label: {
                            ZenCard {
                                Text(audit.vehicleHint ?? "Dealer quote").font(.headline)
                                Text("Quoted \(Money.format(audit.quotedOtd))").foregroundStyle(.secondary)
                            }
                        }.buttonStyle(.plain)
                    }
                    Button("Clear saved audits", role: .destructive) { history = []; saveHistory() }
                }
            }.padding(20)
        }.scrollDismissesKeyboard(.interactively).background(ZenTheme.background).navigationTitle("Quote audit").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItemGroup(placement: .keyboard) { Spacer(); Button("Done") { editing = false } } }
            .fileImporter(isPresented: $selectingFile, allowedContentTypes: [.pdf, .png, .jpeg, .plainText, UTType(filenameExtension: "eml") ?? .data]) { selection in
                do { file = try selection.get() } catch { self.error = error.localizedDescription }
            }
            .task {
                if let data = try? Data(contentsOf: historyURL), let saved = try? JSONDecoder().decode([QuoteAudit].self, from: data) { history = saved }
            }
    }
    private func audit() async {
        editing = false
        working = true; error = nil; result = nil
        let scoped = file?.startAccessingSecurityScopedResource() ?? false
        defer { if scoped { file?.stopAccessingSecurityScopedResource() }; working = false }
        do {
            let audit = try await store.api.audit(text: text, file: file)
            result = audit
            history.insert(audit, at: 0)
            history = Array(history.prefix(20))
            saveHistory()
        } catch { self.error = error.localizedDescription }
    }
    private func saveHistory() {
        do {
            try FileManager.default.createDirectory(at: .documentsDirectory, withIntermediateDirectories: true)
            try JSONEncoder().encode(history).write(to: historyURL, options: [.atomic, .completeFileProtection])
            var url = historyURL
            var values = URLResourceValues(); values.isExcludedFromBackup = true
            try url.setResourceValues(values)
        } catch { self.error = "The audit is available, but it could not be saved on this iPhone." }
    }
}

struct AuditResultView: View {
    let audit: QuoteAudit
    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            ZenCard {
                Eyebrow(text: "Your quote, decoded")
                Text(audit.vehicleHint ?? "Quote review").font(.title2.weight(.bold))
                Text(audit.summary)
                HStack { Metric(label: "Quoted OTD", value: Money.format(audit.quotedOtd)); Metric(label: "Clean OTD", value: Money.format(audit.cleanOtd)) }
                StatusPill(text: audit.confidenceLabel + " confidence")
                Text("Clean OTD is a comparison figure. It is not a revised dealer offer.").font(.footnote).foregroundStyle(.secondary)
            }.accessibilityIdentifier("auditResult")
            if !audit.redFlags.isEmpty || !audit.missingItems.isEmpty {
                ZenCard {
                    Label("Items to clarify", systemImage: "exclamationmark.bubble").font(.headline)
                    ForEach(audit.redFlags, id: \.self) { Text("• " + $0) }
                    ForEach(audit.missingItems, id: \.self) { Text("• " + $0).foregroundStyle(.secondary) }
                }
            }
            ZenCard {
                Text("Your next move").font(.headline)
                Text(audit.nextStepRecommendation)
                if !audit.copyableReplyBody.isEmpty {
                    Text(audit.copyableReplyBody).font(.subheadline).textSelection(.enabled)
                    ShareLink(item: audit.copyableReplyBody) { Label("Share clarification draft", systemImage: "square.and.arrow.up") }
                }
            }
        }
    }
}
