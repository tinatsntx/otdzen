import SwiftUI

struct GuideView: View {
    @Environment(AppStore.self) private var store
    var requestID: Int? = nil
    @State private var session: GuideSession?
    @State private var messages: [GuideMessage] = []
    @State private var question = ""
    @State private var loading = false
    @State private var error: String?

    var body: some View {
        ScrollViewReader { scroll in
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    ZenCard {
                        Image(systemName: "sparkles").font(.largeTitle).foregroundStyle(ZenTheme.teal)
                        Text("A little guidance.\nA lot more clarity.").font(.title.weight(.bold))
                        Text(session?.contextSummary ?? "Ask about your quote, compare offers, or prepare the next question for your dealer.").foregroundStyle(.secondary)
                        Text("ZenGuide prepares explanations and drafts. You stay in control of approvals.").font(.footnote).foregroundStyle(.secondary)
                    }
                    if store.buyer == nil {
                        Button("Sign in to use ZenGuide") { store.selectedTab = 0 }.buttonStyle(PrimaryButton())
                    } else {
                        if messages.isEmpty {
                            ForEach(["Explain my best quote", "Which fees should I question?", "What should I do next?"], id: \.self) { prompt in
                                Button(prompt) { question = prompt; Task { await send() } }.buttonStyle(.bordered).disabled(loading)
                            }
                        }
                        ForEach(Array(messages.enumerated()), id: \.offset) { index, message in
                            VStack(alignment: .leading, spacing: 8) {
                                Text(message.role == "buyer" ? "YOU" : "ZENGUIDE").font(.caption.weight(.bold)).tracking(1.2)
                                Text(message.content).textSelection(.enabled)
                            }.padding(18).frame(maxWidth: .infinity, alignment: .leading)
                                .background(message.role == "buyer" ? ZenTheme.aqua.opacity(0.12) : Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 20)).id(index)
                        }
                        if loading { ProgressView("ZenGuide is thinking…") }
                        if let error { ErrorCard(message: error) }
                    }
                }.padding(20)
            }.onChange(of: messages.count) { _, _ in withAnimation { scroll.scrollTo(messages.count - 1, anchor: .bottom) } }
        }
        .background(ZenTheme.background).navigationTitle("ZenGuide").navigationBarTitleDisplayMode(.inline)
        .safeAreaInset(edge: .bottom) {
            if store.buyer != nil {
                HStack(alignment: .bottom) {
                    TextField("Ask about your next move…", text: $question, axis: .vertical).lineLimit(1...5).padding(12).background(.background, in: RoundedRectangle(cornerRadius: 18)).accessibilityIdentifier("guideQuestion")
                    Button { Task { await send() } } label: { Image(systemName: "arrow.up.circle.fill").font(.system(size: 38)) }
                        .disabled(loading || question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || question.count > 4000).accessibilityLabel("Ask ZenGuide")
                }.padding(.horizontal, 16).padding(.vertical, 12).background(.ultraThinMaterial)
            }
        }
        .task(id: store.buyer?.id) { session = nil; messages = [] }
    }
    private func send() async {
        let text = question.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !loading else { return }
        loading = true; error = nil
        defer { loading = false }
        do {
            if session == nil {
                var context: [String: Any] = ["context_type": requestID == nil ? "dashboard" : "vehicle_request"]
                if let requestID { context["context_id"] = String(requestID) }
                session = try await store.api.send("api/zenguide/sessions", method: "POST", json: context)
                messages = session?.messages ?? []
            }
            guard let session else { return }
            let response: GuideResponse = try await store.api.send("api/zenguide/sessions/\(session.sessionId)/messages", method: "POST", json: ["message": text])
            messages.append(.init(id: nil, role: "buyer", content: text))
            messages.append(response.assistantMessage)
            question = ""
        } catch { self.error = error.localizedDescription }
    }
}
