import Foundation
import Security
import LocalAuthentication

enum APIError: LocalizedError {
    case invalidURL, unauthorized, server(Int, String), missingSession, invalidCallback, fileTooLarge
    var errorDescription: String? {
        switch self {
        case .invalidURL: "Use an HTTPS server address, or localhost for development."
        case .unauthorized: "Please sign in to open your buying workspace."
        case let .server(code, message): "\(message) (\(code))"
        case .missingSession: "Sign-in did not return a session. Please try again."
        case .invalidCallback: "The sign-in response could not be verified. Please try again."
        case .fileTooLarge: "Choose a file smaller than 10 MB."
        }
    }
}

struct APIConfiguration: Equatable {
    let baseURL: URL
    let demoBuyerID: Int?
    var isLocal: Bool { ["localhost", "127.0.0.1", "::1"].contains(baseURL.host ?? "") }
    var workspaceURL: URL { URL(string: isLocal ? "http://localhost:3000" : "https://otdzen.app")! }
    static func validated(_ text: String, demoBuyerID: Int? = nil) throws -> Self {
        guard let url = URL(string: text), let host = url.host, url.user == nil, url.password == nil,
              url.query == nil, url.fragment == nil, url.path.isEmpty || url.path == "/",
              url.scheme == "https" || (url.scheme == "http" && ["localhost", "127.0.0.1", "::1"].contains(host))
        else { throw APIError.invalidURL }
        return .init(baseURL: url, demoBuyerID: demoBuyerID)
    }
}

struct SessionVault {
    static func query(_ origin: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.otdzen.ios.session", kSecAttrAccount as String: origin]
    }
    static func contains(_ origin: String) -> Bool {
        var query = query(origin)
        let context = LAContext()
        context.interactionNotAllowed = true
        query[kSecUseAuthenticationContext as String] = context
        query[kSecReturnAttributes as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        let status = SecItemCopyMatching(query as CFDictionary, nil)
        return status == errSecSuccess || status == errSecInteractionNotAllowed
    }

    static func unlock(_ origin: String) async throws -> String {
        let context = LAContext()
        defer { context.invalidate() }
        var error: NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &error) else {
            throw error ?? NSError(domain: "OTDZen", code: 1, userInfo: [NSLocalizedDescriptionKey: "Set up Face ID or a device passcode in Settings to unlock your account."])
        }
        let accepted = try await context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "Unlock your OTDZen account")
        guard accepted else { throw APIError.unauthorized }
        var query = query(origin)
        query[kSecUseAuthenticationContext as String] = context
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        guard status == errSecSuccess, let data = item as? Data,
              let token = String(data: data, encoding: .utf8), !token.isEmpty else { throw APIError.missingSession }
        return token
    }
    static func save(_ token: String, origin: String) throws {
        var error: Unmanaged<CFError>?
        guard let access = SecAccessControlCreateWithFlags(nil, kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly, .userPresence, &error) else {
            throw APIError.server(0, "Set up a device passcode to save your sign-in with Face ID")
        }
        var query = query(origin)
        query[kSecValueData as String] = Data(token.utf8)
        query[kSecAttrAccessControl as String] = access
        clear(origin)
        let status = SecItemAdd(query as CFDictionary, nil)
        guard status == errSecSuccess else { throw APIError.server(Int(status), "Could not save your sign-in securely") }
    }
    static func clear(_ origin: String) { SecItemDelete(query(origin) as CFDictionary) }
}

final class APIClient: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    let configuration: APIConfiguration
    private let credentialsLock = NSLock()
    private var sessionToken: String?
    var hasSession: Bool { credentialsLock.withLock { sessionToken != nil } }
    func setSessionToken(_ token: String?) { credentialsLock.withLock { sessionToken = token } }
    func lockSession() { setSessionToken(nil) }
    lazy var session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 60
        config.timeoutIntervalForResource = 90
        return URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }()
    static var decoder: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }
    init(configuration: APIConfiguration) { self.configuration = configuration }

    func request(_ path: String, method: String = "GET", body: Data? = nil, contentType: String = "application/json") -> URLRequest {
        var request = URLRequest(url: configuration.baseURL.appendingPathComponent(path))
        request.httpMethod = method
        request.httpBody = body
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if body != nil { request.setValue(contentType, forHTTPHeaderField: "Content-Type") }
        if let token = credentialsLock.withLock({ sessionToken }) {
            request.setValue("otdzen_buyer_session=\(token)", forHTTPHeaderField: "Cookie")
        }
        #if DEBUG
        if configuration.isLocal, let buyerID = configuration.demoBuyerID {
            request.setValue(String(buyerID), forHTTPHeaderField: "x-otdzen-buyer-id")
        }
        #endif
        return request
    }

    func send<T: Decodable>(_ path: String, method: String = "GET", json: [String: Any]? = nil) async throws -> T {
        let body = try json.map { try JSONSerialization.data(withJSONObject: $0) }
        let (data, _) = try await execute(request(path, method: method, body: body))
        return try Self.decoder.decode(T.self, from: data)
    }

    func execute(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.data(for: request)
        guard let response = response as? HTTPURLResponse else { throw APIError.server(0, "No response from the server") }
        if response.statusCode == 401 || response.statusCode == 403 { throw APIError.unauthorized }
        guard (200..<300).contains(response.statusCode) else {
            let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            let detail = json?["detail"] as? String ?? "The server could not complete this request. Please try again."
            throw APIError.server(response.statusCode, detail)
        }
        return (data, response)
    }

    func exchange(code: String, verifier: String) async throws {
        let body = try JSONSerialization.data(withJSONObject: ["code": code, "code_verifier": verifier])
        let (_, response) = try await execute(request("api/auth/mobile/exchange", method: "POST", body: body))
        let fields = response.allHeaderFields.reduce(into: [String: String]()) { $0[String(describing: $1.key)] = String(describing: $1.value) }
        guard let url = response.url, let cookie = HTTPCookie.cookies(withResponseHeaderFields: fields, for: url).first(where: { $0.name == "otdzen_buyer_session" }) else { throw APIError.missingSession }
        try SessionVault.save(cookie.value, origin: configuration.baseURL.absoluteString)
        setSessionToken(cookie.value)
    }

    func audit(text: String, file: URL?) async throws -> QuoteAudit {
        let boundary = "OTDZen-" + UUID().uuidString
        var body = Data()
        func append(_ text: String) { body.append(Data(text.utf8)) }
        append("--\(boundary)\r\nContent-Disposition: form-data; name=\"raw_text\"\r\n\r\n\(text)\r\n")
        if let file {
            let values = try file.resourceValues(forKeys: [.fileSizeKey])
            guard (values.fileSize ?? 0) <= 10 * 1024 * 1024 else { throw APIError.fileTooLarge }
            let data = try Data(contentsOf: file)
            guard data.count <= 10 * 1024 * 1024 else { throw APIError.fileTooLarge }
            let ext = file.pathExtension.lowercased()
            let mime = ["pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "eml": "message/rfc822", "txt": "text/plain"][ext] ?? "application/octet-stream"
            let filename = file.lastPathComponent.replacingOccurrences(of: "\"", with: "").replacingOccurrences(of: "\r", with: "").replacingOccurrences(of: "\n", with: "")
            append("--\(boundary)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"\(filename)\"\r\nContent-Type: \(mime)\r\n\r\n")
            body.append(data)
            append("\r\n")
        }
        append("--\(boundary)--\r\n")
        let (data, _) = try await execute(request("api/public/quote-audit", method: "POST", body: body, contentType: "multipart/form-data; boundary=\(boundary)"))
        return try Self.decoder.decode(QuoteAudit.self, from: data)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        // API calls never forward a session cookie to a redirect destination.
        completionHandler(nil)
    }
}
