import AuthenticationServices
import CryptoKit
import UIKit

enum PKCE {
    static func random() throws -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else { throw APIError.invalidCallback }
        return encode(Data(bytes))
    }
    static func encode(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }
    static func challenge(_ verifier: String) -> String { encode(Data(SHA256.hash(data: Data(verifier.utf8)))) }
    static func verifiedCode(_ url: URL, state: String) throws -> String {
        // Browsers can carry an empty # through redirects; it contains no callback data.
        guard url.scheme == "app.otdzen.ios", url.host == "auth", url.path.isEmpty,
              url.user == nil, url.password == nil, url.port == nil, (url.fragment ?? "").isEmpty,
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.queryItems?.filter({ $0.name == "state" }).count == 1,
              components.queryItems?.first(where: { $0.name == "state" })?.value == state,
              components.queryItems?.filter({ $0.name == "code" }).count == 1,
              let code = components.queryItems?.first(where: { $0.name == "code" })?.value,
              code.count == 43, code.range(of: "^[A-Za-z0-9_-]{43}$", options: .regularExpression) != nil else { throw APIError.invalidCallback }
        return code
    }
}

@MainActor
protocol BrowserAuthenticating {
    func signIn(provider: String, api: APIClient) async throws -> String
}

@MainActor
final class BrowserAuthentication: NSObject, BrowserAuthenticating, ASWebAuthenticationPresentationContextProviding {
    private var session: ASWebAuthenticationSession?

    func signIn(provider: String, api: APIClient) async throws -> String {
        let verifier = try PKCE.random()
        let state = try PKCE.random()
        var components = URLComponents(url: api.configuration.baseURL.appendingPathComponent("api/auth/mobile/start"), resolvingAgainstBaseURL: false)!
        components.queryItems = [URLQueryItem(name: "provider", value: provider), URLQueryItem(name: "state", value: state), URLQueryItem(name: "code_challenge", value: PKCE.challenge(verifier))]
        defer { session = nil }
        let callback: URL = try await withCheckedThrowingContinuation { continuation in
            let session = ASWebAuthenticationSession(url: components.url!, callbackURLScheme: "app.otdzen.ios") { url, error in
                if let error = error as? ASWebAuthenticationSessionError, error.code == .canceledLogin {
                    continuation.resume(throwing: CancellationError())
                }
                else if let error { continuation.resume(throwing: error) }
                else if let url { continuation.resume(returning: url) }
                else { continuation.resume(throwing: APIError.invalidCallback) }
            }
            session.presentationContextProvider = self
            session.prefersEphemeralWebBrowserSession = true
            self.session = session
            if !session.start() { continuation.resume(throwing: APIError.missingSession) }
        }
        return try await api.exchange(code: PKCE.verifiedCode(callback, state: state), verifier: verifier)
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows).first(where: \.isKeyWindow) ?? ASPresentationAnchor()
    }
}
