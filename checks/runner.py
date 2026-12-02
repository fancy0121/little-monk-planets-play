"""Check the game's audio graph in Mobile Safari through Apple's WebDriver."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

def call(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request("http://127.0.0.1:4445" + path, data=data,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=150) as reply:
            return json.load(reply)["value"]
    except urllib.error.HTTPError as error:
        raise RuntimeError(error.read().decode()) from error

def script(session, code):
    return call(session + "/execute/sync", {"script": code, "args": []})

devices = json.loads(subprocess.check_output(["xcrun", "simctl", "list", "devices", "available", "-j"]))["devices"]
candidates = [(runtime, dev) for runtime, devs in devices.items() if ".iOS-" in runtime
              for dev in devs if dev["name"].startswith("iPhone")]
if not candidates:
    raise RuntimeError("No iOS simulator runtime on runner")
runtime, device = sorted(candidates, key=lambda pair: tuple(int(v) for v in pair[0].split(".iOS-")[1].split("-")), reverse=True)[0]
udid = device["udid"]
print("Apple simulator:", runtime, device["name"], flush=True)
subprocess.run(["xcrun", "simctl", "bootstatus", udid, "-b"], check=True, timeout=420)
subprocess.run(["sudo", "safaridriver", "--enable"], check=True)
driver = subprocess.Popen(["/usr/bin/safaridriver", "-p", "4445"])
server = subprocess.Popen(["python3", "-m", "http.server", "8765", "--bind", "127.0.0.1", "--directory", "checks"])
try:
    for _ in range(24):
        try:
            call("/status")
            break
        except OSError:
            time.sleep(1)
    config = {"browserName": "Safari", "platformName": "iOS", "safari:useSimulator": True, "safari:deviceUDID": udid}
    session_info = call("/session", {"capabilities": {"alwaysMatch": config}})
    path = "/session/" + session_info["sessionId"]
    print("Session:", json.dumps(session_info["capabilities"]), flush=True)
    call(path + "/url", {"url": "http://127.0.0.1:8765/index.html"})
    button = call(path + "/element", {"using": "css selector", "value": "button"})
    call(path + "/element/" + next(iter(button.values())) + "/click", {})
    for _ in range(75):
        state = script(path, "return document.documentElement.dataset.result||''")
        if state:
            break
        time.sleep(1)
    raw = script(path, "return document.querySelector('output').textContent")
    print("AUDIO RESULT", raw, flush=True)
    result = json.loads(raw)
    assert state == "pass" and result["ok"] and result["trusted"] and "iPhone" in result["userAgent"]
finally:
    driver.terminate()
    server.terminate()
