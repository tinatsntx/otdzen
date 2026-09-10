import XCTest
@testable import OTDZen

final class OTDZenTests: XCTestCase {
    func testPKCEUsesRFC7636S256Vector() throws {
        XCTAssertEqual(PKCE.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
        let first = try PKCE.random()
        XCTAssertEqual(first.count, 43)
        XCTAssertNotEqual(first, try PKCE.random())
    }

    func testCallbackRejectsStateMismatchDuplicateParametersAndForeignRoutes() throws {
        let code = String(repeating: "a", count: 43)
        let good = "app.otdzen.ios://auth?code=\(code)&state=expected"
        XCTAssertEqual(try PKCE.verifiedCode(URL(string: good)!, state: "expected"), code)
        for bad in [good + "&state=expected", good + "&code=\(code)", good.replacingOccurrences(of: "expected", with: "wrong"), good.replacingOccurrences(of: "://auth?", with: "://other?"), good.replacingOccurrences(of: "://auth?", with: "://auth/path?"), good.replacingOccurrences(of: "app.otdzen.ios:", with: "https:"), good + "#fragment"] {
            XCTAssertThrowsError(try PKCE.verifiedCode(URL(string: bad)!, state: "expected"), bad)
        }
    }

    func testCallbackAcceptsEmptyBrowserFragment() throws {
        let code = String(repeating: "a", count: 43)
        for suffix in ["", "#"] {
            let callback = URL(string: "app.otdzen.ios://auth?code=\(code)&state=expected\(suffix)")!
            XCTAssertEqual(try PKCE.verifiedCode(callback, state: "expected"), code)
        }
        let tampered = URL(string: "app.otdzen.ios://auth?code=\(code)&state=wrong#")!
        XCTAssertThrowsError(try PKCE.verifiedCode(tampered, state: "expected"))
    }

    func testDevelopmentHeadersCannotEscapeLoopback() throws {
        for address in ["http://localhost:8000", "http://127.0.0.1:8000"] {
            let client = APIClient(configuration: try .validated(address, demoBuyerID: 3))
            XCTAssertEqual(client.request("api/auth/me").value(forHTTPHeaderField: "x-otdzen-buyer-id"), "3")
        }
        let production = APIClient(configuration: try .validated("https://api.otdzen.app", demoBuyerID: 3))
        XCTAssertNil(production.request("api/auth/me").value(forHTTPHeaderField: "x-otdzen-buyer-id"))
        for invalid in ["http://api.otdzen.app", "http://192.168.1.10:8000", "https://user:password@api.otdzen.app", "https://api.otdzen.app/path", "https://api.otdzen.app?token=x", "file:///tmp/local"] {
            XCTAssertThrowsError(try APIConfiguration.validated(invalid), invalid)
        }
    }

    func testLocalAPIContractsAndQuoteAudit() async throws {
        let client = APIClient(configuration: try .validated("http://localhost:8000", demoBuyerID: 3))
        let buyer: Buyer = try await client.send("api/auth/me")
        XCTAssertEqual(buyer.id, 3)
        let requests: [VehicleRequest] = try await client.send("api/vehicle-requests")
        XCTAssertFalse(requests.isEmpty)
        let stats: DashboardStats = try await client.send("api/dashboard/stats")
        XCTAssertGreaterThan(stats.quotesReceived, 0)
        let _: [Approval] = try await client.send("api/approvals")
        // Upstream intentionally hides internal/demo dealers from comparisons.
        let _: [Quote] = try await client.send("api/vehicle-requests/\(requests[0].id)/compare-table")
        let audit = try await client.audit(text: "2026 Honda CR-V EX-L\nSelling price: $35,000\nDoc fee: $225\nNitrogen: $399\nTax: $2,200\nTitle and registration: $200\nOut the door total: $38,024", file: nil)
        XCTAssertNotNil(audit.quotedOtd)
        XCTAssertFalse(audit.summary.isEmpty)
        let session: GuideSession = try await client.send("api/zenguide/sessions", method: "POST", json: ["context_type": "vehicle_request", "context_id": String(requests[0].id)])
        let reply: GuideResponse = try await client.send("api/zenguide/sessions/\(session.sessionId)/messages", method: "POST", json: ["message": "Which fees should I question?"])
        XCTAssertFalse(reply.assistantMessage.content.isEmpty)
    }

    func testQuoteComparisonDecodesServerFields() throws {
        let data = Data(#"{"quote_id":12,"dealer_name":"Example dealer","quoted_otd":38024,"clean_otd":37625,"suspicious_fees_total":399,"parse_confidence":0.95,"quote_status":"normalized","suspicious_fee_lines":[{"label":"Nitrogen","amount":399}]}"#.utf8)
        let quote = try APIClient.decoder.decode(Quote.self, from: data)
        XCTAssertEqual(quote.id, 12)
        XCTAssertEqual(quote.cleanOtd, 37625)
        XCTAssertEqual(quote.suspiciousFeeLines.first?.label, "Nitrogen")
    }

    @MainActor func testBackgroundLockRemovesSessionAndPrivateWorkspace() throws {
        let client = APIClient(configuration: try .validated("https://session-lock-test.invalid"))
        client.setSessionToken("test-session")
        let store = AppStore(api: client)
        store.buyer = Buyer(id: 7, email: "test@example.invalid", legalName: "Test", homeState: "TX")
        let previousView = store.viewIdentity
        XCTAssertEqual(client.request("api/auth/me").value(forHTTPHeaderField: "Cookie"), "otdzen_buyer_session=test-session")
        store.lockForBackground()
        XCTAssertNil(client.request("api/auth/me").value(forHTTPHeaderField: "Cookie"))
        XCTAssertNil(store.buyer)
        XCTAssertNotEqual(store.viewIdentity, previousView)
    }

    @MainActor func testLockedWorkspaceCannotRefreshWithoutUnlocking() async throws {
        let client = APIClient(configuration: try .validated("https://locked-session.invalid"))
        let store = AppStore(api: client)
        store.isLocked = true
        await store.refresh()
        XCTAssertNil(store.buyer)
        XCTAssertNil(store.error)
        XCTAssertFalse(store.loading)
        XCTAssertNil(client.request("api/auth/me").value(forHTTPHeaderField: "Cookie"))
    }

    @MainActor func testSignInSurvivesBackgroundAndReturnToApp() async throws {
        let client = try authClient()
        let authentication = PendingAuthentication()
        var saved: [String] = []
        let store = AppStore(api: client, authentication: authentication, saveSession: { token, _ in saved.append(token) })
        let started = expectation(description: "Browser opened")
        authentication.started = { started.fulfill() }
        let login = Task { await store.signIn("google") }
        await fulfillment(of: [started], timeout: 3)
        store.lockForBackground()
        XCTAssertTrue(store.isSigningIn)
        store.becameActive()
        authentication.complete(.success("test-session"))
        await login.value
        XCTAssertEqual(saved, ["test-session"])
        XCTAssertEqual(store.buyer?.id, 7)
        XCTAssertTrue(client.hasSession)
        XCTAssertFalse(store.isSigningIn)
        XCTAssertNil(store.error)
    }

    @MainActor func testSignInCompletingInBackgroundKeepsWorkspaceLocked() async throws {
        let client = try authClient()
        let authentication = PendingAuthentication()
        var saved = false
        let store = AppStore(api: client, authentication: authentication, saveSession: { _, _ in saved = true })
        let started = expectation(description: "Browser opened")
        authentication.started = { started.fulfill() }
        let login = Task { await store.signIn("google") }
        await fulfillment(of: [started], timeout: 3)
        store.lockForBackground()
        authentication.complete(.success("test-session"))
        await login.value
        XCTAssertTrue(saved)
        XCTAssertTrue(store.isLocked)
        XCTAssertFalse(client.hasSession)
        XCTAssertNil(store.buyer)
        store.becameActive()
        await store.refresh()
        XCTAssertNil(store.buyer) // A saved background session still requires Face ID.
    }

    @MainActor func testSignOutRejectsLateBrowserResultBeforeSavingSession() async throws {
        let client = try authClient()
        let authentication = PendingAuthentication()
        var saved = false
        let store = AppStore(api: client, authentication: authentication, saveSession: { _, _ in saved = true })
        let started = expectation(description: "Browser opened")
        authentication.started = { started.fulfill() }
        let login = Task { await store.signIn("google") }
        await fulfillment(of: [started], timeout: 3)
        await store.signOut()
        authentication.complete(.success("stale-session"))
        await login.value
        XCTAssertFalse(saved)
        XCTAssertFalse(client.hasSession)
        XCTAssertFalse(store.api.hasSession)
        XCTAssertNil(store.buyer)
        XCTAssertFalse(store.isSigningIn)
    }

    @MainActor func testLateSignedOutRefreshCannotInvalidateSignIn() async throws {
        let client = try authClient()
        let requestStarted = expectation(description: "Initial signed-out request")
        var initialRequest: AuthTestURLProtocol?
        AuthTestURLProtocol.holdSignedOutRequest = { request in
            initialRequest = request
            requestStarted.fulfill()
        }
        defer { AuthTestURLProtocol.holdSignedOutRequest = nil }
        let authentication = PendingAuthentication()
        let store = AppStore(api: client, authentication: authentication, saveSession: { _, _ in })
        let initialRefresh = Task { await store.refresh() }
        await fulfillment(of: [requestStarted], timeout: 3)
        let loginStarted = expectation(description: "Browser opened")
        authentication.started = { loginStarted.fulfill() }
        let login = Task { await store.signIn("google") }
        await fulfillment(of: [loginStarted], timeout: 3)
        try XCTUnwrap(initialRequest).respond(status: 401, body: "{}")
        await initialRefresh.value
        await store.refresh() // Pull-to-refresh during browser login must also be ignored.
        XCTAssertTrue(store.isSigningIn)
        authentication.complete(.success("test-session"))
        await login.value
        XCTAssertEqual(store.buyer?.id, 7)
        XCTAssertTrue(client.hasSession)
        XCTAssertNil(store.error)
    }

    @MainActor func testCancelledBrowserSignInCanBeRetriedWithoutAnError() async throws {
        let client = try authClient()
        let authentication = PendingAuthentication()
        let store = AppStore(api: client, authentication: authentication, saveSession: { _, _ in })
        for _ in 0..<2 {
            let started = expectation(description: "Browser opened")
            authentication.started = { started.fulfill() }
            let login = Task { await store.signIn("google") }
            await fulfillment(of: [started], timeout: 3)
            authentication.complete(.failure(CancellationError()))
            await login.value
            XCTAssertNil(store.error)
            XCTAssertFalse(store.isSigningIn)
            XCTAssertFalse(client.hasSession)
        }
    }

    func testCodeExchangeDoesNotActivateSessionBeforeStoreAcceptsIt() async throws {
        let client = try authClient()
        let token = try await client.exchange(code: String(repeating: "a", count: 43), verifier: String(repeating: "b", count: 43))
        XCTAssertEqual(token, "exchanged-session")
        XCTAssertFalse(client.hasSession)
        XCTAssertNil(client.request("api/auth/me").value(forHTTPHeaderField: "Cookie"))
    }

    private func authClient() throws -> APIClient {
        let client = APIClient(configuration: try .validated("https://native-auth-tests.invalid"))
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [AuthTestURLProtocol.self]
        client.session = URLSession(configuration: configuration)
        addTeardownBlock { client.session.invalidateAndCancel() }
        return client
    }
}

@MainActor private final class PendingAuthentication: BrowserAuthenticating {
    var started: (() -> Void)?
    private var continuation: CheckedContinuation<String, Error>?
    func signIn(provider: String, api: APIClient) async throws -> String {
        try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation
            started?()
        }
    }
    func complete(_ result: Result<String, Error>) {
        continuation?.resume(with: result)
        continuation = nil
    }
}

private final class AuthTestURLProtocol: URLProtocol {
    static var holdSignedOutRequest: ((AuthTestURLProtocol) -> Void)?
    override class func canInit(with request: URLRequest) -> Bool { request.url?.host == "native-auth-tests.invalid" }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        switch request.url!.path {
        case "/api/auth/me":
            if request.value(forHTTPHeaderField: "Cookie") == nil, let hold = Self.holdSignedOutRequest {
                hold(self)
            } else {
                respond(body: #"{"id":7,"email":"test@example.invalid","legal_name":"Test","home_state":"TX"}"#)
            }
        case "/api/dashboard/stats":
            respond(body: #"{"active_requests":0,"pending_approvals":0,"quotes_received":0}"#)
        case "/api/auth/mobile/exchange":
            respond(body: "{}", headers: ["Set-Cookie": "otdzen_buyer_session=exchanged-session; Path=/; Secure; HttpOnly"])
        case "/api/auth/logout": respond(body: "{}")
        case "/api/vehicle-requests", "/api/approvals": respond(body: "[]")
        default: respond(status: 404, body: "{}")
        }
    }
    func respond(status: Int = 200, body: String, headers: [String: String] = [:]) {
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: headers)!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(body.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}
