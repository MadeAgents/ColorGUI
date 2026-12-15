# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Android device over ADB. Replace it with any object that has the same four methods:
screenshot(), installed_apps(), current_app() and execute(action)."""
import base64
import logging
import re
import subprocess
import time

logger = logging.getLogger(__name__)
KEYCODES = {"Back": 4, "Home": 3, "Enter": 66, "Menu": 82}


class AdbDevice:
    def __init__(self, apps, serial=None, settle_seconds=5.0):
        """apps: {app name shown to the model: Android package name}"""
        self.apps = apps
        self.adb = ["adb"] + (["-s", serial] if serial else [])
        self.settle_seconds = settle_seconds

    def _run(self, *args):
        return subprocess.run(
            [*self.adb, *args], check=True, capture_output=True, timeout=30).stdout

    def _shell(self, *args):
        return self._run("shell", *map(str, args)).decode("utf-8", "replace")

    def screenshot(self):
        return self._run("exec-out", "screencap", "-p")

    def installed_apps(self):
        packages = set(re.findall(r"package:(\S+)", self._shell("pm", "list", "packages")))
        return [name for name, package in self.apps.items() if package in packages]

    def current_app(self):
        match = re.search(r"mCurrentFocus=.*?\s([\w.]+)/", self._shell("dumpsys", "window"))
        package = match.group(1) if match else ""
        return next((name for name, value in self.apps.items() if value == package), "")

    def execute(self, action):
        kind = action.type
        if kind == "click":
            self._tap(action.points[0])
        elif kind == "double_click":
            self._tap(action.points[0])
            self._tap(action.points[0])
        elif kind == "long_press":
            self._shell("input", "swipe", *action.points[0], *action.points[0], 1000)
        elif kind == "swipe":
            self._shell("input", "swipe", *action.points[0], *action.points[1], 500)
        elif kind == "type":
            self._tap(action.points[0])
            time.sleep(1)
            # Typing replaces the old text and needs the ADBKeyboard input method.
            # Base64 keeps Chinese intact and model output out of the device shell.
            self._shell("am", "broadcast", "-a", "ADB_CLEAR_TEXT")
            encoded = base64.b64encode(action.text.encode("utf-8")).decode("ascii")
            self._shell("am", "broadcast", "-a", "ADB_INPUT_B64", "--es", "msg", encoded)
        elif kind == "system_button":
            self._shell("input", "keyevent", KEYCODES[action.button])
        elif kind == "screenshot":
            self._shell("input", "keyevent", 120)
        elif kind == "open":
            package = self.apps.get(action.text)
            if package:
                self._shell("monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", 1)
            else:
                logger.warning("unknown app %r: add it to apps.json", action.text)
        # "wait" and "answer" do not touch the screen.
        time.sleep(self.settle_seconds)

    def _tap(self, point):
        self._shell("input", "tap", *point)
