import SwiftUI

@MainActor @Observable
final class AppStore {
    var api: APIClient
    var buyer: Buyer?
    var requests: [VehicleRequest] = []
    var approvals: [Approval] = []
    var stats: DashboardStats?
    var loading = false
    var error: String?
    var selectedTab = 0
    var isLocked = false
    var isUnlocking = false
    var viewIdentity = UUID()
    private let authentication: any BrowserAuthenticating
    private let saveSession: (String, String) throws -> Void
    private var signInAttempt: UUID?
    private var isInBackground = false
    var isSigningIn: Bool { signInAttempt != nil }
    private var workspaceVersion = 0

    init(api: APIClient? = nil, authentication: (any BrowserAuthenticating)? = nil,
         saveSession: @escaping (String, String) throws -> Void = SessionVault.save) {
        self.authentication = authentication ?? BrowserAuthentication()
        self.saveSession = saveSession
        if let api {
            self.api = api
            isLocked = SessionVault.contains(api.configuration.baseURL.absoluteString)
            return
        }
        #if DEBUG
        let address = UserDefaults.standard.string(forKey: "apiAddress") ?? "http://localhost:8000"
        let demoID = UserDefaults.standard.integer(forKey: "demoBuyerID")
        self.api = APIClient(configuration: (try? .validated(address, demoBuyerID: demoID > 0 ? demoID : nil)) ?? .init(baseURL: URL(string: "http://localhost:8000")!, demoBuyerID: nil))
        #else
        self.api = APIClient(configuration: .init(baseURL: URL(string: "https://api.otdzen.app")!, demoBuyerID: nil))
        #endif
        isLocked = SessionVault.contains(self.api.configuration.baseURL.absoluteString)
    }

    var hasSavedSession: Bool { SessionVault.contains(api.configuration.baseURL.absoluteString) }

    func unlockWithFaceID() async {
        guard !isUnlocking, !isSigningIn, !isInBackground else { return }
        isUnlocking = true; error = nil
        let version = workspaceVersion
        let client = api
        defer { isUnlocking = false }
        do {
            let token = try await SessionVault.unlock(client.configuration.baseURL.absoluteString)
            guard version == workspaceVersion else { return }
            client.setSessionToken(token)
            isLocked = false
            await refresh()
        } catch { self.error = error.localizedDescription }
    }

    func becameActive() { isInBackground = false }

    func lockForBackground() {
        isInBackground = true
        workspaceVersion += 1
        guard api.hasSession || hasSavedSession || buyer != nil else { return }
        api.lockSession()
        isLocked = hasSavedSession
        clearWorkspace()
        selectedTab = 0
        viewIdentity = UUID()
    }

    func refresh() async {
        guard !loading, !isLocked, !isSigningIn, !isInBackground else { return }
        let version = workspaceVersion
        let api = api
        loading = true
        error = nil
        defer { if version == workspaceVersion { loading = false } }
        do {
            let buyer: Buyer = try await api.send("api/auth/me")
            guard version == workspaceVersion else { return }
            self.buyer = buyer
            async let requests: [VehicleRequest] = api.send("api/vehicle-requests")
            async let approvals: [Approval] = api.send("api/approvals")
            async let stats: DashboardStats = api.send("api/dashboard/stats")
            let workspace = try await (requests, approvals, stats)
            guard version == workspaceVersion else { return }
            (self.requests, self.approvals, self.stats) = workspace
        } catch APIError.unauthorized {
            if version == workspaceVersion {
                let hadPrivateWorkspace = self.buyer != nil || api.hasSession
                api.lockSession()
                SessionVault.clear(api.configuration.baseURL.absoluteString)
                isLocked = false
                clearWorkspace()
                if hadPrivateWorkspace { viewIdentity = UUID() }
            }
        } catch {
            if version == workspaceVersion { self.error = error.localizedDescription }
        }
    }

    func signIn(_ provider: String) async {
        guard !isSigningIn, !isUnlocking else { return }
        error = nil
        clearWorkspace() // Ignore an earlier signed-out refresh that finishes during login.
        let attempt = UUID()
        signInAttempt = attempt
        let client = api
        defer { if signInAttempt == attempt { signInAttempt = nil } }
        do {
            let token = try await authentication.signIn(provider: provider, api: client)
            // App switches may happen during Google verification. Explicit sign-out or
            // server changes invalidate the attempt; going to the background does not.
            guard signInAttempt == attempt else { return }
            try saveSession(token, client.configuration.baseURL.absoluteString)
            signInAttempt = nil
            if isInBackground {
                client.lockSession()
                isLocked = true
                return
            }
            client.setSessionToken(token)
            isLocked = false
            await refresh()
        } catch {
            if signInAttempt == attempt, !(error is CancellationError) {
                self.error = error.localizedDescription
            }
        }
    }

    func signOut() async {
        let client = api
        let request = client.request("api/auth/logout", method: "POST")
        signInAttempt = nil
        SessionVault.clear(client.configuration.baseURL.absoluteString)
        client.lockSession()
        isLocked = false
        #if DEBUG
        UserDefaults.standard.removeObject(forKey: "demoBuyerID")
        api = APIClient(configuration: .init(baseURL: client.configuration.baseURL, demoBuyerID: nil))
        #endif
        clearWorkspace()
        viewIdentity = UUID()
        let version = workspaceVersion
        // Revoke the captured session after local sign-out; a late callback cannot restore it.
        do { _ = try await client.execute(request) }
        catch {
            if version == workspaceVersion {
                self.error = "Signed out on this iPhone. Server revocation could not be confirmed while offline."
            }
        }
    }

    func clearWorkspace() { workspaceVersion += 1; loading = false; buyer = nil; requests = []; approvals = []; stats = nil }

    func resolveApproval(_ approval: Approval, action: String) async {
        do {
            let _: JSONValue = try await api.send("api/approvals/\(approval.id)/\(action)", method: "POST")
            await refresh()
        } catch {
            self.error = error.localizedDescription
        }
    }

    #if DEBUG
    func configure(address: String, demoBuyerID: Int?) async throws {
        let configuration = try APIConfiguration.validated(address, demoBuyerID: demoBuyerID)
        signInAttempt = nil
        clearWorkspace()
        api.lockSession()
        api = APIClient(configuration: configuration)
        isLocked = SessionVault.contains(configuration.baseURL.absoluteString)
        UserDefaults.standard.set(address, forKey: "apiAddress")
        UserDefaults.standard.set(demoBuyerID ?? 0, forKey: "demoBuyerID")
        await refresh()
    }
    #endif
}

// Small response sink for endpoints whose payload has no UI representation.
enum JSONValue: Decodable {
    case value
    init(from decoder: Decoder) throws { self = .value }
}
