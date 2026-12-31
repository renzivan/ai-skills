import XCTest

/// Base class for a throwaway end-to-end test: copy this file into the UI test target of the worktree and
/// subclass it. Every `step` leaves its pictures, the box on what was tapped and its result as attachments,
/// which `ios_steps.py` turns into the report's steps. A failed step is recorded and the next one still runs.
///
///     final class SaveNoteE2E: E2ECase {
///         func testSaveNote() {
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

    /// The app that must be in front for a tap or a picture. Point it at another app while a step is meant to be there.
    var app = XCUIApplication()
    let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    private var number = 0
    private var shots: [[String: Any]] = []
    private var seen: [String] = []
    /// Only touched on the main thread, where XCTest runs a UI test and records its issues.
    nonisolated(unsafe) private var problems: [String] = []

    /// The start and end marks are how `ios_steps.py` knows a run that was cut short (a crash, a simulator shut down).
    override func setUp() async throws {
        continueAfterFailure = true
        attach(XCTAttachment(string: "start"), "start")
    }

    override func tearDown() async throws { attach(XCTAttachment(string: "end"), "end") }

    nonisolated override func record(_ issue: XCTIssue) {
        problems.append(issue.compactDescription)
        super.record(issue)
    }

    func step(_ title: String, _ body: () throws -> Void) {
        number += 1
        (shots, seen, problems) = ([], [], [])
        do { try body() } catch { XCTFail("\(error)") }
        Thread.sleep(forTimeInterval: 0.6)  // the last change settles before its picture
        do { try shot("After") } catch { XCTFail("no After picture: \(error)") }
        if !problems.isEmpty, app.state == .runningForeground { attach(XCTAttachment(string: app.debugDescription), "tree") }
        let result: [String: Any] = [
            "at": Date().timeIntervalSince1970, "title": title, "status": problems.isEmpty ? "PASS" : "FAIL",
            "proof": (problems + seen).joined(separator: "\n"), "shots": shots,
        ]
        let json = try! JSONSerialization.data(withJSONObject: result)
        attach(XCTAttachment(string: String(decoding: json, as: UTF8.self)), "result")
    }

    func tap(_ element: XCUIElement) throws {
        try reach(element)
        try shot("Before", element)
        element.tap()
    }

    func type(_ text: String, into field: XCUIElement) throws {
        try tap(field)
        field.typeText(text)
    }

    /// The proof of a step: this is on screen.
    func see(_ element: XCUIElement, timeout: TimeInterval = 10) throws {
        guard element.waitForExistence(timeout: timeout) else { throw Problem(description: "never on screen: \(element)") }
        seen.append("On screen: \(element.label)")
    }

    func gone(_ element: XCUIElement, timeout: TimeInterval = 10) throws {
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

    private func reach(_ element: XCUIElement) throws {
        if element.waitForExistence(timeout: 10), element.isHittable { return }
        for _ in 0..<6 {
            try calm()
            app.swipeUp()
            if element.exists, element.isHittable { return }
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
