import SwiftUI

@main
struct OTDZenApp: App {
    @Environment(\.scenePhase) private var scenePhase
    @State private var store = AppStore()
    var body: some Scene {
        WindowGroup {
            RootView().environment(store).tint(ZenTheme.teal)
                .id(store.viewIdentity)
                .task { await store.refresh() }
                .onChange(of: scenePhase) { _, phase in
                    if phase == .background { store.lockForBackground() }
                    if phase == .active { store.becameActive() }
                }
                .overlay {
                    if scenePhase != .active && store.buyer != nil {
                        ZStack { ZenTheme.background.ignoresSafeArea(); Image(systemName: "lock.shield").font(.system(size: 60)).foregroundStyle(ZenTheme.teal) }
                    }
                }
        }
    }
}

struct RootView: View {
    @Environment(AppStore.self) private var store
    var body: some View {
        @Bindable var store = store
        TabView(selection: $store.selectedTab) {
            NavigationStack { DashboardView() }.tabItem { Label("Overview", systemImage: "square.grid.2x2") }.tag(0)
            NavigationStack { AuditView() }.tabItem { Label("Quote audit", systemImage: "doc.text.magnifyingglass") }.tag(1)
            NavigationStack { GuideView() }.tabItem { Label("ZenGuide", systemImage: "sparkles") }.tag(2)
            NavigationStack { AccountView() }.tabItem { Label("Account", systemImage: "person.crop.circle") }.tag(3)
        }
    }
}

#Preview { RootView().environment(AppStore()) }
