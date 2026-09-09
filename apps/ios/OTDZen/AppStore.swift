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
    private let authentication = BrowserAuthentication()
    private var workspaceVersion = 0

    init(api: APIClient? = nil) {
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
        guard !isUnlocking else { return }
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

    func lockForBackground() {
        workspaceVersion += 1
        guard api.hasSession || hasSavedSession || buyer != nil else { return }
        api.lockSession()
        isLocked = hasSavedSession
        clearWorkspace()
        selectedTab = 0
        viewIdentity = UUID()
    }

    func refresh() async {
        guard !loading, !isLocked else { return }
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
        error = nil
        let version = workspaceVersion
        let client = api
        do {
            try await authentication.signIn(provider: provider, api: client)
            guard version == workspaceVersion else {
                client.lockSession()
                isLocked = hasSavedSession
                return
            }
            isLocked = false
            await refresh()
        } catch { self.error = error.localizedDescription }
    }

    func signOut() async {
        // The backend revokes the signed session version when reachable.
        do { let _: [String: JSONValue] = try await api.send("api/auth/logout", method: "POST") }
        catch { self.error = "Signed out on this iPhone. Server revocation could not be confirmed while offline." }
        SessionVault.clear(api.configuration.baseURL.absoluteString)
        api.lockSession()
        isLocked = false
        #if DEBUG
        UserDefaults.standard.removeObject(forKey: "demoBuyerID")
        api = APIClient(configuration: .init(baseURL: api.configuration.baseURL, demoBuyerID: nil))
        #endif
        clearWorkspace()
        viewIdentity = UUID()
    }

    func clearWorkspace() { workspaceVersion += 1; loading = false; buyer = nil; requests = []; approvals = []; stats = nil }

    #if DEBUG
    func configure(address: String, demoBuyerID: Int?) async throws {
        let configuration = try APIConfiguration.validated(address, demoBuyerID: demoBuyerID)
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
