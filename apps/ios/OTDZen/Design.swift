import SwiftUI

enum ZenTheme {
    static let navy = Color(red: 15/255, green: 23/255, blue: 42/255)
    static let teal = Color(red: 0/255, green: 128/255, blue: 146/255)
    static let aqua = Color(red: 18/255, green: 181/255, blue: 203/255)
    static let background = Color(uiColor: .systemGroupedBackground)
}

struct ZenCard<Content: View>: View {
    @ViewBuilder let content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 16) { content }
            .frame(maxWidth: .infinity, alignment: .leading).padding(20)
            .background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 24))
    }
}

struct Eyebrow: View {
    let text: String
    var body: some View { Text(text.uppercased()).font(.caption.weight(.bold)).tracking(1.8).foregroundStyle(ZenTheme.teal) }
}

struct StatusPill: View {
    let text: String
    var body: some View { Text(text.readable).font(.caption.weight(.semibold)).padding(.horizontal, 10).padding(.vertical, 6).background(ZenTheme.aqua.opacity(0.12), in: Capsule()).foregroundStyle(ZenTheme.teal) }
}

struct ErrorCard: View {
    let message: String
    var retry: (() -> Void)?
    var body: some View {
        ZenCard {
            Label("Something needs attention", systemImage: "exclamationmark.circle").font(.headline)
            Text(message).font(.subheadline).foregroundStyle(.secondary)
            if let retry { Button("Try again", action: retry).buttonStyle(.bordered) }
        }
        .accessibilityIdentifier("errorCard")
    }
}

struct Metric: View {
    let label: String
    let value: String
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(value).font(.title2.weight(.bold)).monospacedDigit()
            Text(label).font(.caption).foregroundStyle(.secondary)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct PrimaryButton: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.headline).frame(maxWidth: .infinity).padding(.vertical, 16)
            .background(ZenTheme.teal.opacity(configuration.isPressed ? 0.7 : 1), in: RoundedRectangle(cornerRadius: 16)).foregroundStyle(.white)
    }
}
