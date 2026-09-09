import Foundation

struct Buyer: Codable {
    let id: Int
    let email: String
    let legalName: String
    let homeState: String?
}

struct DashboardStats: Codable {
    let activeRequests: Int
    let pendingApprovals: Int
    let quotesReceived: Int
}

struct VehicleRequest: Codable, Identifiable {
    let id: Int
    let make: String
    let model: String
    let trim: String
    let yearRange: String?
    let purchaseState: String?
    let searchCity: String?
    let targetOtd: Double?
    let walkAwayOtd: Double?
    let financeMode: String
    let radiusMiles: Int
    let status: String
    let dealersContacted: Int
    let bestCleanOtd: Double?
    var title: String { [yearRange, make, model].compactMap { $0 }.joined(separator: " ") }
    var searchArea: String { [searchCity, purchaseState].compactMap { $0 }.joined(separator: ", ") }
}

struct FeeLine: Codable, Identifiable {
    var id: String { label + String(amount ?? 0) }
    let label: String
    let amount: Double?
}

struct Quote: Codable, Identifiable {
    var id: Int { quoteId }
    let quoteId: Int
    let dealerName: String
    let quotedOtd: Double
    let cleanOtd: Double
    let suspiciousFeesTotal: Double
    let parseConfidence: Double
    let quoteStatus: String
    let suspiciousFeeLines: [FeeLine]
}

struct Approval: Codable, Identifiable {
    let id: Int
    let gateType: String
    let summary: String
    let status: String
}

struct QuoteAudit: Codable {
    let auditSessionId: String?
    let vehicleHint: String?
    let quotedOtd: Double?
    let cleanOtd: Double?
    let summary: String
    let verdict: String
    let confidenceLabel: String
    let redFlags: [String]
    let missingItems: [String]
    let copyableReplyBody: String
    let nextStepRecommendation: String
    let fees: [FeeLine]
}

struct GuideMessage: Codable, Identifiable {
    let id: Int?
    let role: String
    let content: String
}

struct GuideSession: Codable {
    let sessionId: Int
    let contextSummary: String
    let messages: [GuideMessage]
    let suggestedActions: [String]
}

struct GuideResponse: Codable {
    let assistantMessage: GuideMessage
}

enum Money {
    static func format(_ value: Double?) -> String {
        guard let value, value.isFinite else { return "Pending" }
        return value.formatted(.currency(code: "USD").precision(.fractionLength(0)))
    }
}

extension String {
    var readable: String { replacingOccurrences(of: "_", with: " ").capitalized }
}
