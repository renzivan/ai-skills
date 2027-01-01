# Mobile runs (iOS and Android)

Read this beside `SKILL.md` only when the task is mobile: the user asks for iOS, Android, a simulator, an emulator, a phone or a device, or the change is in mobile app code.
Everything in `SKILL.md` still holds (what to test, worktree, report, finish); this file covers only what differs.
The result is the same as on the web: every step has its pictures, a box on what was tapped, and PASS or FAIL.

## 1. Which device

| The user said | Do |
|---|---|
| "on my phone", "on my iPhone", "on the device" | That is the go-ahead: build, install and test on the plugged-in phone, start to finish, without asking again. |
| "simulator" or "emulator" | Use that, without asking. |
| Neither | Follow the project's or workspace's `CLAUDE.md` if it names a device; otherwise ask once: "Simulator or plugged-in device?" |

- The repo has both an iOS and an Android app and the task does not say which: test the one the change is in, both when it is in both.
  Each platform is its own run and report; finish one and close its simulator or emulator before starting the other.
- With no human to ask (a background agent), use the simulator or emulator and say so in the report's `env`.

## 2. Tools

- iOS needs Xcode (`xcodebuild -version`, `xcrun simctl help`); missing: install Xcode from the App Store, then `sudo xcode-select -s /Applications/Xcode.app`.
- Android needs `adb`, which is often not on `PATH`: look in `$ANDROID_HOME/platform-tools/` and `~/Library/Android/sdk/platform-tools/` before calling it missing, and call it by full path.
  Missing: install Android Studio, or `brew install --cask android-platform-tools`.
- Never install a tool silently and never edit the user's shell config: give the command and wait.
  With no human, end the run BLOCKED.

## 3. The device

**Plugged-in phone**: test only on that phone, never also on a simulator or emulator.

- iPhone: `xcrun devicectl list devices --json-output <tmp>/devices.json`.
  It counts when `hardwareProperties.platform` is `iOS` and `connectionProperties.transportType` is `wired`; a phone paired over Wi-Fi only shows `localNetwork`.
  Its UDID for `xcodebuild` is `hardwareProperties.udid`.
- Android: `adb devices -l`; a phone shows `device` with `usb:`, and `unauthorized` means the USB debugging prompt on the phone is waiting for a tap.
- None found, or locked: say what to check (cable, phone unlocked, "Trust this computer" on iPhone, Developer Mode on iOS, USB debugging on Android) and wait.
  With no human, record a `BLOCKED` step with what was checked and the detection output as its proof, and stop.

**What goes on the user's phone** is a separate test app beside their own, so their app, data and sign-in stay as they are:

- iOS: give the build another bundle id and the name "<App> Test", with the signing team the project uses.
  Set the project's own setting for the id where it has one; overriding `PRODUCT_BUNDLE_IDENTIFIER` for the whole build gives every embedded bundle the same id and breaks their resources.
  Remove entitlements the new id is not registered for (push, associated domains, app groups) in the worktree, and list what therefore could not be tested.
- Android: an `applicationIdSuffix` and another app name on the debug build, in the worktree.
- The change needs the real id (push, universal links, an upgrade over old data): install over the user's app only when that keeps its data (iOS: same team; Android: same signing key, `adb install -r`), use it as it is, and never sign out, delete, buy or sign up in it.
  An install that would first need an uninstall wipes their data: stop and ask.

**Simulator or emulator**:

- iOS: pick one that is shut down from `xcrun simctl list devices available`, and `xcrun simctl boot <udid>`.
  A booted one belongs to somebody else (another session, the user): never install or test on it, and never address `booted`, only the UDID.
- Android: `emulator -list-avds` (in `<sdk>/emulator/`), then start one in the background with `emulator -avd <name> -no-snapshot-save -no-window -no-audio` and wait for `adb -s <serial> shell getprop sys.boot_completed` to print `1`.
- Always pass `adb -s <serial>`: a phone may be plugged in alongside the emulator.
- Shut down only what you started (`xcrun simctl shutdown <udid>`, `adb -s <serial> emu kill`).

**Start clean**, so an old sign-in or old data never decides a result: remove the test app before installing it (`xcrun simctl uninstall <udid> <id>`, `xcrun devicectl device uninstall app --device <udid> <id>`, `adb -s <serial> uninstall <id>`), only ever the separate test app or an app on a simulator or emulator.
A change to stored data also needs the upgrade tested: install the old build, use it, then install the new one over it.

The device label for the manifest's `device` is name · OS · kind: `iPhone 17 · iOS 26.4 · Simulator`, `Pixel 8 · Android 15 · Emulator`, `Galaxy S24 · Android 15 · Phone`.
Android's come from `getprop ro.product.model` and `ro.build.version.release`; an emulator's name is its AVD name.

## 4. Build

- Build in the skill's worktree with the project's own commands (its `CLAUDE.md`, `README` or scripts): a debug build pointed at dev or staging, or at the project's offline sample data if it has one.
  Copy the gitignored config the build needs (`local.properties`, `GoogleService-Info.plist` and the like) from the main checkout.
- **A server on this computer** is not `localhost` everywhere:

  | From | Reach it at |
  |---|---|
  | iOS simulator | `localhost` |
  | Android emulator or USB phone | `localhost`, after `adb -s <serial> reverse tcp:<port> tcp:<port>` (remove it at the end with `reverse --remove`) |
  | iPhone | the computer's Wi-Fi address (`ipconfig getifaddr en0`), with the server listening on it and both on the same network; iOS asks once to allow the local network |

  Plain `http` must be allowed by the app's debug build; if it is not, say so instead of changing the project.
- **Sign-in**: use the project's own way to start signed in (a launch argument, a test token, sample data) or a test account from its docs; an emailed code comes from the local server's log.
  Google or Apple sign-in, or an account nobody gave you: ask the user to sign in on the device while you wait; with no human, that step is BLOCKED.
- iOS: `xcodebuild build -project <p> -scheme <s> -configuration Debug -destination 'id=<udid>' -derivedDataPath <tmp>/dd` (`-workspace` where there is one); the app is then in `<tmp>/dd/Build/Products/Debug-iphonesimulator/` or `Debug-iphoneos/`.
  Keep `<tmp>` outside the repo and delete it at cleanup: big iOS build folders fill disks.
  XcodeGen projects need `xcodegen generate` first.
- Android: `./gradlew assembleDebug` with the project's flags; if Java is missing, point `JAVA_HOME` at Android Studio's bundled JDK (`/Applications/Android Studio.app/Contents/jbr/Contents/Home`).
  Its output stays in the worktree and goes with it.
  Install with `adb -s <serial> install -r <apk>`.
- Never ask which framework it is: the project's files say so, and the drivers below work on any installed app.
  - **Capacitor** (`capacitor.config.*`; with `quasar.config.*` it is Quasar, inside `src-capacitor/`): build the web part and copy it in first (Quasar: `npx quasar build -m capacitor -T <ios|android> --skip-pkg -d`; otherwise the project's web build, then `npx cap sync <ios|android>`), then build the native project: `ios/App` with scheme `App`, `android` with `./gradlew assembleDebug`.
    The separate test app for a real phone: change the bundle id of the `App` target, or the `applicationIdSuffix`, in the worktree's native project.
  - React Native, Expo and Flutter: build the native project they generate with their own command, with the JavaScript bundled in (no Metro server).
    This is not verified yet by this skill: say so in the report.
- Builds are heavy: look for a running `xcodebuild` or Gradle build first and wait for it, and never build two at once.
- Check that the build succeeded before running anything: a failed one can leave a broken app behind.
- Record the commit and the build (variant, flags, app id) for the manifest's `commit` and `build`.

## 5. Driving iOS

The skill brings its own small test project, `<skill-dir>/scripts/ios-runner`, which drives any installed app by its bundle id, so the app's project needs no UI test target and is never changed.

1. Build the app (section 4) and install it: `xcrun simctl install <udid> <App.app>`, or `xcrun devicectl device install app --device <udid> <App.app>`.
   Copy `ios-runner` to `<tmp>/ios-runner` and write one throwaway test in its `Tests` folder (every Swift file there is built) that subclasses `E2ECase`, sets `app` to the app's bundle id, and has one `step` per check on your list; the example is at the top of `Tests/E2ECase.swift`.
2. `step` takes the picture before each `tap`, the picture after, and the result, and goes on to the next step when one fails; `see` and `gone` are the proof, `answer("Allow")` presses a button of a system question.
   A test that was aborted, crashed or lost its device before its last step adds a BLOCKED step: run it again, it is not a pass.
  It never presses or takes a picture while a message banner is up or another app is in front.
3. Take launch arguments and element names from the project's existing UI tests, if it has any; for an unknown screen, read the element tree a failed step leaves (`e2e-…-tree.txt`).
4. Build the test once, then run it as often as needed; a result bundle path must not exist yet:

```bash
cd <tmp>/ios-runner
xcodebuild build-for-testing -project E2ERunner.xcodeproj -scheme E2ERunner -destination 'id=<udid>' -derivedDataPath <tmp>/runner-dd
xcodebuild test-without-building -project E2ERunner.xcodeproj -scheme E2ERunner -destination 'id=<udid>' -derivedDataPath <tmp>/runner-dd \
  -only-testing:E2ERunner/<Class> -collect-test-diagnostics never -resultBundlePath <tmp>/run.xcresult
xcrun xcresulttool export attachments --path <tmp>/run.xcresult --output-path <tmp>/att
python3 <skill-dir>/scripts/ios_steps.py <tmp>/att <workdir>     # steps.json and shots/
```

On a real iPhone add `-allowProvisioningUpdates DEVELOPMENT_TEAM=<team> PRODUCT_BUNDLE_IDENTIFIER=<test app id>.runner` to both `xcodebuild` calls, and ask the user to keep it unlocked: the first run may ask for the passcode to allow UI automation.
This driver is verified on simulators, not yet on a real iPhone: say so in the report until a run has proved it.

## 6. Driving Android

Write a throwaway Python script in the temp folder that uses `<skill-dir>/scripts/android_steps.py`, with one `step` per check on your list (the example is at the top of that file).
It finds things by their words, takes the picture before each `tap` and after, goes on when a step fails, and turns pop-up notifications off for the run and back on after it.
It writes `steps.json`, `shots/` and `app-log-errors.json` into the `workdir`.

- `p.launch(fresh=True)` wipes the app's data first; on a real phone it refuses unless you say `test_app=True` for a separate test app.
- Answer a permission question by its words (`p.tap('Allow')`), or grant it before with `p.sh('pm', 'grant', <package>, <permission>)` when the question is not what is tested.
- A deep link: `p.sh('am', 'start', '-a', 'android.intent.action.VIEW', '-d', '<url>')`.
- `p.nodes()` lists everything on screen with its words and box.
- `p.see` looks only at what is on screen: `p.scroll()` first for something further down.

**The project's own device tests** (UI tests, Maestro flows, `adb` scripts): run the ones that cover a check as well, and put their result in a step's `proof`.
They do not replace the steps, which are what give the report its pictures.

## 7. Web pages inside an app (Capacitor, Cordova, web views)

Both drivers read and press a web page like any other screen. What differs:

- Names are as shown: a button styled in capitals is `YES, CANCEL`, whatever the source says.
- iOS: list options, menu rows and cards are rarely `buttons` or `staticTexts`; `words("Large 100 GB")` finds anything by its words.
- An icon button without an `aria-label` has no name: use the text beside it, and report the missing label as a finding.
- The page's own errors (`console.error`) are in Android's `app-log-errors.json`, but not in any iOS log: on iOS leave `console_errors` out.
- The same pages also run in a browser: for a change that is only in the web part, the normal run in `SKILL.md` is faster and shows failed requests too; test the app for what only the app has (push, camera, files, the keyboard, safe areas, the back button).

## 8. Also look at

For a change the user can see, add one step each for what applies, and put the device back afterwards:

| Look | iOS simulator | Android |
|---|---|---|
| Dark and light | `simctl ui <udid> appearance dark` | `cmd uimode night yes` |
| Large text | `simctl ui <udid> content_size accessibility-large` | `settings put system font_scale 1.3` |
| Small screen | the smallest iPhone in `simctl list` | `wm size 720x1280` and `wm density 320`, then `wm size reset` and `wm density reset` |
| Closed and reopened | `app.terminate()`, `app.launch()` | `p.launch()` |
| No connection | no switch: stop the local server | `cmd connectivity airplane-mode enable` |

On the user's own phone, change none of its settings: check only closed and reopened, and say the rest was not checked.

## 9. Errors

- `console_errors` is the app's own error log for the whole run (the report titles it "App log errors").
  - iOS simulator, in the background: `xcrun simctl spawn <udid> log stream --style compact --predicate 'process == "<AppName>" AND (messageType == error OR messageType == fault) AND NOT subsystem IN {"com.apple.dt.xctest", "com.apple.Accessibility"}'`; the two subsystems left out are XCUITest's own noise.
  - Real iPhone: there is no simple log stream, so leave `console_errors` out; crashes still show as failed steps.
  - Android: `app-log-errors.json` from the driver.
- `failed_requests`: from the local server's log, or the app's own log where it prints its requests.
- **Leave out a list you did not collect**: the report then says "not collected".
  An empty list says you looked and found none.

## 10. The report

Same report step (`build_report.py` draft, then `run.py finish`), same manifest, with these differences:

- `steps` is `steps.json`; give each step a plain-words `caption`, and add to its `proof` what only you know (a server's answer, a project test's result).
- `device`: the device label; `build`: what was built; `project`: the repo name (required, since there is no `base_url`); leave out `base_url`.
- `BLOCKED` is a step status for a run that could not go on (no device, missing tool, nobody to answer); the banner is BLOCKED unless a step failed.
- Look at the report before announcing it: each box on what was tapped, nothing private from the user's phone in a picture.
- A step that failed because the test was wrong (a name, a timing) is fixed and run again, never reported as the app's fault nor changed to PASS by hand.

## 11. Cleanup

Shut down the simulators and emulators you started, delete the temp build and result folders, and remove the worktree (it takes the throwaway test with it).
On the user's phone, leave the test app installed so they can try it, and say its name; the test runner app (`…xctrunner`) is removed.
If the run installed over their own app, say so.
