import XCTest

final class OTDZenUITests: XCTestCase {
    @MainActor func testLocalWorkspaceQuoteAuditAndAccount() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-apiAddress", "http://localhost:8000", "-demoBuyerID", "3"]
        app.launch()
        XCTAssertTrue(app.staticTexts["Your next car.\nA clearer deal."].waitForExistence(timeout: 20))
        attach(app, name: "Overview")
        app.tabBars.buttons["Account"].tap()
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "ZenGuide Demo Buyer")).firstMatch.waitForExistence(timeout: 10))
        app.tabBars.buttons["Quote audit"].tap()
        let editor = app.textViews["quoteText"]
        XCTAssertTrue(editor.waitForExistence(timeout: 10))
        editor.tap()
        editor.typeText("2026 Honda CR-V EX-L\nSelling price: $35,000\nDoc fee: $225\nNitrogen: $399\nTax: $2,200\nTitle and registration: $200\nOut the door total: $38,024")
        app.swipeUp()
        app.buttons["reviewQuote"].tap()
        XCTAssertTrue(app.staticTexts["YOUR QUOTE, DECODED"].waitForExistence(timeout: 45))
        app.swipeUp()
        attach(app, name: "Quote audit")
        app.tabBars.buttons["ZenGuide"].tap()
        let prompt = app.buttons["Which fees should I question?"]
        XCTAssertTrue(prompt.waitForExistence(timeout: 10))
        prompt.tap()
        XCTAssertTrue(app.staticTexts["YOU"].waitForExistence(timeout: 30))
        attach(app, name: "ZenGuide")
    }

    @MainActor private func attach(_ app: XCUIApplication, name: String) {
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = name
        screenshot.lifetime = .keepAlways
        add(screenshot)
    }
}
