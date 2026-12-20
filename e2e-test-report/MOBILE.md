# Mobile runs (iOS and Android)

Read this beside `SKILL.md` only when the task is mobile: the user asks for iOS, Android, a simulator, an emulator, a phone or a device, or the change is in mobile app code.
Everything in `SKILL.md` still holds (what to test, worktree, report, finish); this file covers only what differs.

## 1. Ask first

- Ask "Simulator or plugged-in device?" unless the user already said.
  If the repo has both an iOS and an Android app and the task does not say which, ask the platform in the same question.
- With no human to ask (a background agent), use the simulator or emulator and say so in the report's `env`.

## 2. Tools

- iOS needs Xcode (`xcodebuild -version`, `xcrun simctl help`); missing: install Xcode from the App Store, then `sudo xcode-select -s /Applications/Xcode.app`.
- Android needs `adb`, which is often not on `PATH`: look in `$ANDROID_HOME/platform-tools/` and `~/Library/Android/sdk/platform-tools/` before calling it missing, and call it by full path.
  Missing: install Android Studio, or `brew install --cask android-platform-tools`.
- Never install anything silently and never edit the user's shell config: give the command and wait.
  With no human, end the run BLOCKED.

## 3. The device

**Plugged-in device**: test only on that device, never also on a simulator or emulator.

- iPhone: `xcrun devicectl list devices --json-output <tmp>/devices.json`.
  It counts when `hardwareProperties.platform` is `iOS` and `connectionProperties.transportType` is `wired`; a phone paired over Wi-Fi only shows `localNetwork`.
  Its UDID for `xcodebuild` is `hardwareProperties.udid`.
- Android: `adb devices -l`; a phone shows `device` with `usb:`, and `unauthorized` means the USB debugging prompt on the phone is waiting for a tap.
- None found: say what to check (cable, phone unlocked, "Trust this computer" on iPhone, Developer Mode on iOS, USB debugging on Android) and wait.
  With no human, record a `BLOCKED` step with what was checked and the detection output as its proof, and stop.
- Installing the test build replaces the app already on the phone: do it only after the user says yes.
  Use the app as it is: never log out, delete data, buy, or sign up.

**Simulator or emulator**:

- iOS: pick one from `xcrun simctl list devices available` and `xcrun simctl boot <udid>`.
  Always address it by UDID, never `booted`: another simulator may be running.
- Android: `emulator -list-avds` (in `<sdk>/emulator/`), then start one in the background with `emulator -avd <name> -no-snapshot-save -no-window -no-audio` and wait for `adb -s <serial> shell getprop sys.boot_completed` to print `1`.
- Always pass `adb -s <serial>`: a phone may be plugged in alongside the emulator.
- Shut down only what you started (`xcrun simctl shutdown <udid>`, `adb -s <serial> emu kill`).

The device label, for the shot labels and the manifest's `device`, is name · OS · kind: `iPhone 17 · iOS 26.4 · Simulator`, `Pixel 8 · Android 15 · Emulator`, `Galaxy S24 · Android 15 · Phone`.
Android's come from `getprop ro.product.model` and `ro.build.version.release`; an emulator's name is its AVD name.

## 4. Build

- Build in the skill's worktree with the project's own commands (its `CLAUDE.md`, `README` or scripts): a debug build pointed at dev or staging, or at the project's offline sample data if it has one.
  Copy the gitignored config the build needs (`local.properties`, `GoogleService-Info.plist` and the like) from the main checkout.
- iOS: give every `xcodebuild` call `-derivedDataPath <tmp>/dd` and `-resultBundlePath <tmp>/run.xcresult`, in a temp folder outside the repo; big iOS build folders fill disks, so delete them at cleanup.
  XcodeGen projects need `xcodegen generate` first.
- Android: `./gradlew assembleDebug` with the project's flags; if Java is missing, point `JAVA_HOME` at Android Studio's bundled JDK (`/Applications/Android Studio.app/Contents/jbr/Contents/Home`).
  Its output stays in the worktree and goes with it.
  Install with `adb -s <serial> install -r <apk>`.
- Record the commit and the build (variant and flags) for the manifest's `commit` and `build`.

## 5. Driving iOS: XCUITest

The project's own UI test target drives the app, on a simulator and a plugged-in iPhone alike, with the project's own signing.

- No UI test target: say so; adding one is a project change, so ask the user, and with no human end BLOCKED.
- Reuse existing UI tests where they already cover a check; for the rest, write one throwaway test file into the UI test target **in the worktree only**.
  An XcodeGen or folder-synced target picks the file up (run `xcodegen generate` again); otherwise add the class to the end of an existing UI test file.
  Name the method anything but `testRun`, which clashes with `XCTest.testRun`.
- Before each tap, attach a screenshot and the element's frame in points with the screen size:

```swift
func tap(_ e: XCUIElement, _ name: String) {
    XCTAssertTrue(e.waitForExistence(timeout: 10), name)
    let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
    shot.name = name; shot.lifetime = .keepAlways; add(shot)
    let f = e.frame, s = app.frame.size
    let frame = XCTAttachment(string: "{\"x\":\(f.minX),\"y\":\(f.minY),\"w\":\(f.width),\"h\":\(f.height),\"screen_w\":\(s.width),\"screen_h\":\(s.height)}")
    frame.name = name + "-frame"; frame.lifetime = .keepAlways; add(frame)
    e.tap()
}
```

- To see what is on screen, attach `app.debugDescription` (the element tree, cheap text) from a test; prefer it to screenshots for finding elements.
- Run only your tests: `xcodebuild test -project <p> -scheme <s> -destination 'id=<udid>' -only-testing:<UITestTarget>/<Class> -derivedDataPath <tmp>/dd -resultBundlePath <tmp>/run.xcresult`.
  For several rounds, `build-for-testing` once, then `test-without-building` with the same paths; a result bundle path must not exist yet.
- Export the evidence: `xcrun xcresulttool export attachments --path <tmp>/run.xcresult --output-path <tmp>/att`.
  Its `manifest.json` maps each file to `suggestedHumanReadableName` (your attachment name plus a suffix).
- Real iPhone: the same command with the phone's UDID, adding `-allowProvisioningUpdates` if the project's signing asks for it.
  Not yet verified on a real iPhone by this skill: say so in the report if it misbehaves.

## 6. Driving Android: adb

- Read the screen: `adb -s <serial> exec-out uiautomator dump /dev/tty` prints the tree as XML with each node's `text`, `content-desc`, `clickable` and `bounds="[x1,y1][x2,y2]"` in pixels.
  It fails while something animates: retry for a few seconds.
- Compose often puts the words on a child node: tap and box the smallest `clickable` node that contains them.
- Act: `input tap <x> <y>`, `input text <text>` (spaces as `%s`), `input swipe <x1> <y1> <x2> <y2>`, `input keyevent KEYCODE_BACK`, all under `adb -s <serial> shell`.
- Launch: `am start -n <package>/<activity>`; a deep link: `am start -a android.intent.action.VIEW -d <url>`.
- Screenshot: `adb -s <serial> exec-out screencap -p > shots/<name>.png`, before the tap as on the web.

## 7. Errors

Collect the app's errors for the whole run and put them in the manifest's `console_errors` (the report titles them "App log errors").

- iOS simulator, in the background: `xcrun simctl spawn <udid> log stream --style compact --predicate 'process == "<AppName>" AND (messageType == error OR messageType == fault) AND NOT subsystem IN {"com.apple.dt.xctest", "com.apple.Accessibility"}'`; the two subsystems left out are XCUITest's own noise.
- Real iPhone: there is no simple CLI log stream; report crashes and failures from the test result, and say the device log was not collected.
- Android, in the background: `adb -s <serial> logcat -c`, launch, then `adb -s <serial> logcat --pid=$(adb -s <serial> shell pidof <package>) '*:E'`; restart it after a relaunch (new pid), and check `adb -s <serial> logcat -b crash -d` at the end.

## 8. The report

Same report step (`build_report.py` draft, then `run.py finish`), same manifest, with these differences:

- `device`: the device label; `build`: what was built; `project`: the repo name (required, since there is no `base_url`); leave out `base_url`.
- Marks: iOS frames go in as they are, in points, with the shot's `viewport` set to `screen_w` × `screen_h` (the screenshot is that times the device scale); Android bounds go in as pixels with `viewport` the screenshot's size (`wm size`).
- Shot labels are the device label, with `Before · ` or `After · ` in front where a step has both.
- `BLOCKED` is a step status for a run that could not go on (no device, missing tool, nobody to answer); the banner is BLOCKED unless a step failed.
- Look at the report before announcing it: each box on what was tapped, portrait shots side by side.

## 9. Cleanup

Shut down the simulators and emulators you started, delete the temp build and result folders, and remove the worktree (it takes the throwaway test with it).
Leave a test build installed on a real phone as it is, and tell the user it replaced their app.
