import XCTest

/// Base class for a throwaway end-to-end test of any installed app, native or web-based: put the test beside this
/// file in a copy of `ios-runner`. Every `step` leaves its pictures, the box on what was tapped and its result as attachments,
/// which `ios_steps.py` turns into the report's steps. A failed step is recorded and the next one still runs.
///
///     final class SaveNoteE2E: E2ECase {
///         func testSaveNote() {
///             app = XCUIApplication(bundleIdentifier: "com.example.app")
///             app.launch()
///             step("A new note is saved") {
///                 try tap(app.buttons["New note"])
///                 try type("Milk", into: app.textFields["Title"])
///                 try tap(app.buttons["Save"])
///                 try see(app.staticTexts["Milk"])
///             }
///         }
///     }
@MainActor
class E2ECase: XCTestCase {
    struct Problem: Error, CustomStringConvertible { let description: String }

    /// The app that must be in front for a tap or a picture; every test sets it first. Point it at another app while a
    /// step is meant to be there. No default: a plain `XCUIApplication()` crashes in a runner without a target app.
    var app: XCUIApplication!
    let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    private var number = 0
    private var running: String?
    private var shots: [[String: Any]] = []
    private var seen: [String] = []
    /// Only touched on the main thread, where XCTest runs a UI test and records its issues.
    nonisolated(unsafe) private var problems: [String] = []

    /// The start and end marks are how `ios_steps.py` knows a run that was cut short (a crash, a simulator shut down).
    override func setUp() async throws {
        continueAfterFailure = true
        attach(XCTAttachment(string: "start"), "start")
    }

    /// XCTest can abort a test in the middle of a step: that step is a FAIL, and without an end mark the rest is BLOCKED.
    override func tearDown() async throws {
        if let running { result(running) } else { attach(XCTAttachment(string: "end"), "end") }
    }

    nonisolated override func record(_ issue: XCTIssue) {
        problems.append(issue.compactDescription)
        super.record(issue)
    }

    func step(_ title: String, _ body: () throws -> Void) {
        number += 1
        running = title
        (shots, seen, problems) = ([], [], [])
        do { try body() } catch { XCTFail("\(error)") }
        Thread.sleep(forTimeInterval: 0.6)  // the last change settles before its picture
        do { try shot("After") } catch { XCTFail("no After picture: \(error)") }
        if !problems.isEmpty, app.state == .runningForeground { attach(XCTAttachment(string: app.debugDescription), "tree") }
        result(title)
        running = nil
    }

    private func result(_ title: String) {
        let result: [String: Any] = [
            "at": Date().timeIntervalSince1970, "title": title, "status": problems.isEmpty ? "PASS" : "FAIL",
            "proof": (problems + seen).joined(separator: "\n"), "shots": shots,
        ]
        let json = try! JSONSerialization.data(withJSONObject: result)
        attach(XCTAttachment(string: String(decoding: json, as: UTF8.self)), "result")
    }

    /// Anything with these words, whatever its type: a web page's list options and menu rows are rarely buttons or texts.
    func words(_ words: String) -> XCUIElement { app.descendants(matching: .any)[words] }

    func tap(_ found: XCUIElement) throws {
        let element = found.firstMatch  // the same words twice, as web controls have them, would abort the whole test
        try reach(element)
        try shot("Before", element)
        // In a web view `element.tap()` can land beside a small button: press the middle of its box, as a finger would.
        if web { element.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap() } else { element.tap() }
    }

    func type(_ text: String, into field: XCUIElement) throws {
        try tap(field)
        field.firstMatch.typeText(text)
    }

    /// The proof of a step: this is on screen.
    func see(_ found: XCUIElement, timeout: TimeInterval = 10) throws {
        let element = found.firstMatch
        guard element.waitForExistence(timeout: timeout) else { throw Problem(description: "never on screen: \(element)") }
        // It also exists further down the page: bring it into the picture.
        for _ in 0..<6 where !element.frame.intersects(app.frame) { try scroll(to: element) }
        guard element.frame.intersects(app.frame) else { throw Problem(description: "exists, but never came on screen: \(element)") }
        seen.append("On screen: \(element.label)")
    }

    func gone(_ found: XCUIElement, timeout: TimeInterval = 10) throws {
        let element = found.firstMatch
        let words = "\(element)"
        let until = Date().addingTimeInterval(timeout)
        while element.exists {
            if Date() > until { throw Problem(description: "still on screen: \(words)") }
            Thread.sleep(forTimeInterval: 0.3)
        }
        seen.append("No longer on screen: \(words)")
    }

    /// Answers a system question (notifications, camera, location): `answer("Allow")`.
    func answer(_ button: String, timeout: TimeInterval = 10) throws {
        let choice = springboard.alerts.buttons[button].firstMatch
        guard choice.waitForExistence(timeout: timeout) else { throw Problem(description: "no system question with \(button)") }
        try shot("Before", choice)
        choice.tap()
    }

    private func scroll(to element: XCUIElement) throws {
        try calm()
        if element.exists, element.frame.midY < app.frame.minY { app.swipeDown() } else { app.swipeUp() }
    }

    private var web: Bool { app.webViews.firstMatch.exists }

    /// A web view calls words inside a control "not hittable", so there it is: the middle on screen and not under the keyboard.
    private func reachable(_ element: XCUIElement) -> Bool {
        guard element.exists else { return false }
        guard web else { return element.isHittable }
        let middle = CGPoint(x: element.frame.midX, y: element.frame.midY)
        let keyboard = app.keyboards.firstMatch
        return app.frame.contains(middle) && !(keyboard.exists && keyboard.frame.contains(middle))
    }

    private func reach(_ element: XCUIElement) throws {
        if element.waitForExistence(timeout: 10), reachable(element) { return }
        for _ in 0..<6 {
            try scroll(to: element)
            if reachable(element) { return }
        }
        throw Problem(description: element.exists ? "on screen but cannot be tapped: \(element)" : "never on screen: \(element)")
    }

    /// On someone's own phone a message banner can slide in under a tap or into a picture: wait it out, and never act on another app.
    private func calm() throws {
        let banner = springboard.otherElements["NotificationShortLookView"].firstMatch
        let until = Date().addingTimeInterval(20)
        while banner.exists {
            if Date() > until { throw Problem(description: "a notification banner stayed up") }
            Thread.sleep(forTimeInterval: 0.5)
        }
        if app.state != .runningForeground { throw Problem(description: "the app is not in front (closed or crashed?)") }
    }

    private func shot(_ label: String, _ target: XCUIElement? = nil) throws {
        try calm()
        let screen = app.frame
        var entry: [String: Any] = ["viewport": ["w": screen.width, "h": screen.height]]
        if let box = target?.frame.intersection(screen), !box.isEmpty {
            entry["marks"] = [["x": box.minX, "y": box.minY, "w": box.width, "h": box.height]]
        }
        let name = attach(XCTAttachment(screenshot: XCUIScreen.main.screenshot()), "shot\(shots.count + 1)")
        entry["src"] = "shots/\(name).png"
        entry["label"] = label == "Before" && !shots.isEmpty ? "Before \(shots.count + 1)" : label
        shots.append(entry)
    }

    @discardableResult
    private func attach(_ attachment: XCTAttachment, _ kind: String) -> String {
        let method = name.split(separator: " ").last.map { $0.trimmingCharacters(in: CharacterSet(charactersIn: "]")) } ?? "test"
        let title = "e2e-\(method)-\(String(format: "%02d", number))-\(kind)"
        attachment.name = title
        attachment.lifetime = .keepAlways
        add(attachment)
        return title
    }
}
