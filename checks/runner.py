"""Use a trusted tap in Mobile Safari to measure the game's audio output."""
import functools
import http.server
import json
from pathlib import Path
import sys
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request

report = {}
received = threading.Event()


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/result":
            return self.send_error(404)
        size = int(self.headers.get("Content-Length", 0))
        if size <= 0 or size > 16000:
            return self.send_error(400)
        data = json.loads(self.rfile.read(size))
        report.update(data)
        received.set()
        self.send_response(204)
        self.end_headers()


def call(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request("http://127.0.0.1:4445" + path, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=110) as reply:
            return json.load(reply)["value"]
    except urllib.error.HTTPError as err:
        raise RuntimeError(err.read().decode()) from err


def webdriver_tap(udid, url):
    subprocess.run(["sudo", "safaridriver", "--enable"], check=True)
    driver = subprocess.Popen(["safaridriver", "-p", "4445"])
    try:
        for _ in range(20):
            try:
                call("/status")
                break
            except OSError:
                time.sleep(1)
        config = {"browserName": "Safari", "platformName": "iOS",
                  "safari:useSimulator": True, "safari:deviceUDID": udid}
        session = call("/session", {"capabilities": {"alwaysMatch": config}})
        print("Apple WebDriver", session["capabilities"], flush=True)
        path = "/session/" + session["sessionId"]
        call(path + "/url", {"url": url})
        elem = call(path + "/element", {"using": "css selector", "value": "button"})
        call(path + "/element/" + next(iter(elem.values())) + "/click", {})
        if not received.wait(55):
            raise RuntimeError("No measurement returned after WebDriver tap")
    finally:
        driver.terminate()


def native_tap(udid, url, game=False):
    # XCTest taps the visible Mobile Safari web button. The page reports its
    # measurements over loopback, independently of the UI testing framework.
    if not shutil.which("xcodegen"):
        subprocess.run(["brew", "install", "xcodegen"], check=True, timeout=240)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for name in ["App", "Tests"]:
            (work / name).mkdir()
        (work / "project.yml").write_text("""name: AudioCheck
settings:
  base:
    GENERATE_INFOPLIST_FILE: YES
    CODE_SIGNING_ALLOWED: NO
targets:
  ProbeHost:
    type: application
    platform: iOS
    deploymentTarget: "16.0"
    sources: [App]
    settings:
      PRODUCT_BUNDLE_IDENTIFIER: com.littlemonk.audio.probehost
  TapTests:
    type: bundle.ui-testing
    platform: iOS
    deploymentTarget: "16.0"
    sources: [Tests]
    dependencies:
      - target: ProbeHost
    settings:
      PRODUCT_BUNDLE_IDENTIFIER: com.littlemonk.audio.taps
      TEST_TARGET_NAME: ProbeHost
schemes:
  AudioCheck:
    build:
      targets:
        ProbeHost: all
        TapTests: [test]
    test:
      targets: [TapTests]
""")
        (work / "App/Host.swift").write_text("import SwiftUI\n@main struct Host: App { var body: some Scene { WindowGroup { Text(\"Audio check\") } } }")
        (work / "Tests/Tap.swift").write_text("""
import XCTest
final class Tap: XCTestCase {
    func testPlay() throws {
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        safari.activate()
        let play = safari.webViews.buttons["Play six scenes"].firstMatch
        for _ in 0..<15 {
            if play.exists && play.isHittable { play.tap(); return }
            for name in ["Continue","Not Now","Start Browsing","Done"] {
                let button = safari.buttons[name].firstMatch
                if button.exists && button.isHittable { button.tap(); break }
            }
            Thread.sleep(forTimeInterval: 1)
        }
        XCTFail("Safari did not display the page: " + safari.debugDescription)
    }
}
""")
        if game:
            (work / "Tests/Tap.swift").write_text("""
import XCTest
final class Tap: XCTestCase {
    func testPlay() throws {
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        safari.activate()
        func webButton(_ title: String) -> XCUIElement { safari.webViews.buttons[title].firstMatch }
        let pause = webButton("暂停")
        for _ in 0..<45 {
            if pause.exists && pause.isHittable { break }
            for name in ["开始云游","继续云游"] {
                let start = webButton(name)
                if start.exists && start.isHittable { start.tap(); break }
            }
            for name in ["Continue","Not Now","Start Browsing","Done"] {
                let b = safari.buttons[name].firstMatch
                if b.exists && b.isHittable { b.tap(); break }
            }
            Thread.sleep(forTimeInterval: 1)
        }
        XCTAssertTrue(pause.waitForExistence(timeout: 8), safari.debugDescription)
        pause.tap()
        let resume = webButton("回到星球")
        XCTAssertTrue(resume.waitForExistence(timeout: 8), safari.debugDescription)
        resume.tap()
        XCTAssertTrue(pause.waitForExistence(timeout: 8))
    }
}
""")
        subprocess.run(["xcodegen", "generate"], cwd=work, check=True)
        subprocess.run(["xcrun", "simctl", "openurl", udid, url], check=True)
        subprocess.run(["xcodebuild", "-quiet", "-scheme", "AudioCheck", "-destination",
                        "platform=iOS Simulator,id=" + udid, "-parallel-testing-enabled", "NO",
                        "test"], check=True, cwd=work, timeout=390)



def game_smoke(platform, udid=None):
    url = "https://fancy0121.github.io/little-monk-planets-play/"
    subprocess.run(["sudo", "safaridriver", "--enable"], check=True)
    driver = subprocess.Popen(["safaridriver", "-p", "4445"])
    try:
        for _ in range(35):
            try:
                call("/status")
                break
            except OSError:
                time.sleep(1)
        caps = {"browserName": "Safari", "platformName": platform}
        if udid:
            caps.update({"safari:useSimulator": True, "safari:deviceUDID": udid})
        session = call("/session", {"capabilities": {"alwaysMatch": caps}})
        path = "/session/" + session["sessionId"]
        print("GAME BROWSER", session["capabilities"], flush=True)
        call(path + "/url", {"url": url})

        def execute(script):
            return call(path + "/execute/sync", {"script": script, "args": []})

        def click(selector):
            element = call(path + "/element", {"using": "css selector", "value": selector})
            call(path + "/element/" + next(iter(element.values())) + "/click", {})

        for _ in range(60):
            if execute("return !!document.querySelector('#start-game')"):
                break
            time.sleep(1)
        assert execute("return !!document.querySelector('#start-game')"), execute("return document.body.innerText")
        click("#start-game")
        for _ in range(40):
            if execute("return document.querySelector('.worldname')?.textContent === '小庙星'"):
                break
            time.sleep(.5)
        result = execute("""const gl=document.querySelector('canvas').getContext('webgl2');
return {webgl:!!gl, width:gl?.drawingBufferWidth, world:document.querySelector('.worldname').textContent,
source:location.href, build:document.querySelector('script[type=module]').getAttribute('src'), touch:getComputedStyle(document.querySelector('#pad')).display, ua:navigator.userAgent,
saved:!!localStorage.getItem('little-monk.planets.v1'), contextLost:gl?.isContextLost()};""")
        assert result["webgl"] and result["width"] > 0 and not result["contextLost"] and result["saved"] and result["world"] == "小庙星", result
        click(".pause-open")
        assert execute("return !document.querySelector('.panel-mode').hidden")
        click(".panel-mode .primary-action")
        assert execute("return document.querySelector('.game-menu').hidden")
        print("GAME RESULT", json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        driver.terminate()


if "--game-macos" in sys.argv:
    game_smoke("macOS")
    sys.exit(0)

devices = json.loads(subprocess.check_output(["xcrun", "simctl", "list", "devices", "available", "-j"]))["devices"]
candidates = [(runtime, d) for runtime, ds in devices.items() if ".iOS-" in runtime
              for d in ds if d["name"].startswith("iPhone")]
runtime, device = max(candidates, key=lambda p: tuple(map(int, p[0].split(".iOS-")[1].split("-"))))
udid = device["udid"]
print("Apple simulator:", runtime, device["name"], flush=True)
developer = Path(subprocess.check_output(["xcode-select", "-p"], text=True).strip())
subprocess.run(["xcrun", "simctl", "bootstatus", udid, "-b"], check=True, timeout=420)
subprocess.run(["open", "-a", str(developer / "Applications/Simulator.app"), "--args",
                "-CurrentDeviceUDID", udid], timeout=60, check=True)
if "--game-ios" in sys.argv:
    try:
        game_smoke("iOS", udid)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print("Testing game through native Safari UI after driver failure:", error, flush=True)
        native_tap(udid, "https://fancy0121.github.io/little-monk-planets-play/", game=True)
        print("GAME RESULT native iPhone Safari reached the game, paused and resumed", flush=True)
    sys.exit(0)
url = "http://127.0.0.1:8765/index.html"
with http.server.ThreadingHTTPServer(("127.0.0.1", 8765), functools.partial(Handler, directory="checks")) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    subprocess.run(["xcrun", "simctl", "openurl", udid, url], check=True)
    try:
        webdriver_tap(udid, url)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print("Switching to native XCTest tap:", error, flush=True)
        if not received.is_set():
            native_tap(udid, url)
    if not received.wait(60):
        raise RuntimeError("Missing Mobile Safari callback")
    print("AUDIO RESULT", json.dumps(report), flush=True)
    assert report["ok"] and report["trusted"] and report["context"] == "running"
    assert "iPhone" in report["userAgent"] and "Safari/" in report["userAgent"]
