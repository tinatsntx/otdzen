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
}
