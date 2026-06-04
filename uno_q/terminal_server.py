#!/usr/bin/env python3
"""Character-event terminal bridge from local Qwen output to the GIGA display."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
from io import StringIO
import os
import select
import struct
import threading
import time
from urllib.parse import parse_qs, urlparse

import requests
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.text import Text


MAX_HISTORY = 12000
DEFAULT_MODEL_URL = "http://127.0.0.1:8081/v1/chat/completions"
SYSTEM_PROMPT = (
    "You are {model_name} running fully locally on an Arduino UNO Q. "
    "You are shown on a cyberdeck terminal display. Be concise and practical. "
    "Use plain ASCII text only, with no Markdown. Keep answers under 8 lines. "
    "Never invent your identity."
)
INPUT_EVENT = struct.Struct("llHHI")
KEY_DOWN = 1
KEY_SHIFT_LEFT = 42
KEY_SHIFT_RIGHT = 54
KEY_ENTER = 28
KEY_BACKSPACE = 14
KEY_SPACE = 57
KEYS = {
    2: ("1", "!"), 3: ("2", "@"), 4: ("3", "#"), 5: ("4", "$"),
    6: ("5", "%"), 7: ("6", "^"), 8: ("7", "&"), 9: ("8", "*"),
    10: ("9", "("), 11: ("0", ")"), 12: ("-", "_"), 13: ("=", "+"),
    16: ("q", "Q"), 17: ("w", "W"), 18: ("e", "E"), 19: ("r", "R"),
    20: ("t", "T"), 21: ("y", "Y"), 22: ("u", "U"), 23: ("i", "I"),
    24: ("o", "O"), 25: ("p", "P"), 26: ("[", "{"), 27: ("]", "}"),
    30: ("a", "A"), 31: ("s", "S"), 32: ("d", "D"), 33: ("f", "F"),
    34: ("g", "G"), 35: ("h", "H"), 36: ("j", "J"), 37: ("k", "K"),
    38: ("l", "L"), 39: (";", ":"), 40: ("'", '"'), 43: ("\\", "|"),
    44: ("z", "Z"), 45: ("x", "X"), 46: ("c", "C"), 47: ("v", "V"),
    48: ("b", "B"), 49: ("n", "N"), 50: ("m", "M"), 51: (",", "<"),
    52: (".", ">"), 53: ("/", "?"),
}


def rich_boot_banner(model_name: str) -> str:
    output = StringIO()
    console = Console(
        file=output, width=63, color_system=None, force_terminal=False, highlight=False
    )
    body = Text("LOCAL MODEL ONLINE\n")
    body.append(f"MODEL  {model_name}\n")
    body.append("INPUT  Bluetooth keyboard waiting\n")
    body.append("LINK   GIGA terminal transport ready\n")
    body.append("STATE  CHARACTER STREAM // ZERO REFRESH")
    console.print(Panel(body, title=" UNO Q // CYBERDECK ", box=box.ASCII, padding=(0, 1)))
    return output.getvalue()


class TerminalState:
    def __init__(self, model_url: str, model_name: str, model_alias: str) -> None:
        self.model_url = model_url
        self.model_name = model_name
        self.model_alias = model_alias
        self.events: list[tuple[int, int]] = []
        self.sequence = int(time.time())
        self.busy = False
        self.input_buffer = ""
        self.lock = threading.Lock()
        self.emit(0x0C)
        self.write(rich_boot_banner(model_name) + "\n")
        self.write("operator@unoq:~$ ")

    def emit(self, value: int) -> None:
        with self.lock:
            self.sequence += 1
            self.events.append((self.sequence, value))
            if len(self.events) > MAX_HISTORY:
                self.events = self.events[-MAX_HISTORY:]

    def write(self, text: str) -> None:
        cleaned = (
            text.encode("ascii", "replace")
            .decode("ascii")
            .replace("**", "")
            .replace("`", "")
            .replace("\r", "")
        )
        for character in cleaned:
            self.emit(ord(character))

    def events_after(self, sequence: int) -> list[tuple[int, int]]:
        with self.lock:
            return [(number, value) for number, value in self.events if number > sequence]

    def submit(self, prompt: str, echo: bool = True) -> tuple[bool, str]:
        prompt = prompt.strip()
        if not prompt:
            return False, "Prompt is empty."
        with self.lock:
            if self.busy:
                return False, "Local model is still generating."
            self.busy = True
        if echo:
            self.write(prompt + "\n")
        self.write("[QWEN] inference running...\n")
        threading.Thread(target=self._generate, args=(prompt,), daemon=True).start()
        return True, "Prompt accepted."

    def _generate(self, prompt: str) -> None:
        try:
            response = requests.post(
                self.model_url,
                json={
                    "model": self.model_alias,
                    "messages": [
                        {
                            "role": "system",
                            "content": SYSTEM_PROMPT.format(model_name=self.model_name),
                        },
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.5,
                    "max_tokens": 128,
                    "stream": True,
                },
                timeout=180,
                stream=True,
            )
            response.raise_for_status()
            self.write(f"{self.model_alias}@local: ")
            for raw_line in response.iter_lines(decode_unicode=True):
                if not raw_line or not raw_line.startswith("data: "):
                    continue
                data = raw_line[6:]
                if data == "[DONE]":
                    break
                delta = json.loads(data)["choices"][0]["delta"].get("content") or ""
                self.write(delta)
        except Exception as error:
            self.write(f"[ERR ] model error: {error}")
        finally:
            self.write("\n\noperator@unoq:~$ ")
            with self.lock:
                self.busy = False

    def keyboard_character(self, value: str) -> None:
        with self.lock:
            busy = self.busy
        if value == "\b":
            if self.input_buffer:
                self.input_buffer = self.input_buffer[:-1]
                self.emit(8)
            return
        if value == "\n":
            prompt = self.input_buffer.strip()
            self.input_buffer = ""
            self.write("\n")
            if busy:
                self.write("[BUSY] wait for local inference to finish\noperator@unoq:~$ ")
            elif prompt:
                self.submit(prompt, echo=False)
            else:
                self.write("operator@unoq:~$ ")
            return
        if not busy and 32 <= ord(value) <= 126:
            self.input_buffer += value
            self.write(value)


def find_keyboard_devices() -> list[str]:
    devices = []
    for entry in sorted(os.listdir("/dev/input")) if os.path.isdir("/dev/input") else []:
        if not entry.startswith("event"):
            continue
        name_path = f"/sys/class/input/{entry}/device/name"
        try:
            name = open(name_path, encoding="utf-8").read().lower()
        except OSError:
            continue
        if "keyboard" in name or "keychron" in name:
            devices.append(f"/dev/input/{entry}")
    return devices


def keyboard_loop(state: TerminalState) -> None:
    handles: dict[str, object] = {}
    shift = False
    while True:
        for device in find_keyboard_devices():
            if device not in handles:
                try:
                    handles[device] = open(device, "rb", buffering=0)
                    state.write(f"\n[INPUT] bluetooth keyboard attached\noperator@unoq:~$ ")
                except OSError:
                    pass
        readable, _, _ = select.select(list(handles.values()), [], [], 1.0) if handles else ([], [], [])
        for handle in readable:
            data = handle.read(INPUT_EVENT.size)
            if len(data) != INPUT_EVENT.size:
                continue
            _, _, event_type, code, value = INPUT_EVENT.unpack(data)
            if event_type != KEY_DOWN:
                continue
            if code in (KEY_SHIFT_LEFT, KEY_SHIFT_RIGHT):
                shift = value != 0
            elif value in (1, 2):
                if code == KEY_ENTER:
                    state.keyboard_character("\n")
                elif code == KEY_BACKSPACE:
                    state.keyboard_character("\b")
                elif code == KEY_SPACE:
                    state.keyboard_character(" ")
                elif code in KEYS:
                    state.keyboard_character(KEYS[code][1 if shift else 0])


class TerminalHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    state: TerminalState

    def do_GET(self) -> None:
        request = urlparse(self.path)
        params = parse_qs(request.query)
        if request.path == "/events":
            try:
                after = int(params.get("after", ["0"])[0])
            except ValueError:
                after = 0
            payload = "".join(
                f"{number}|{value:02X}\n"
                for number, value in self.state.events_after(after)
            ).encode("ascii")
            self._respond(200, "text/plain; charset=us-ascii", payload)
            return
        if request.path == "/status":
            with self.state.lock:
                status = {
                    "ok": True,
                    "mode": "local_qwen_terminal",
                    "last_event": self.state.sequence,
                    "generating": self.state.busy,
                    "model_name": self.state.model_name,
                    "model_alias": self.state.model_alias,
                }
            self._respond(200, "application/json", json.dumps(status).encode("utf-8"))
            return
        if request.path == "/prompt" and "text" in params:
            accepted, message = self.state.submit(params["text"][0])
            self._respond(202 if accepted else 409, "text/plain", message.encode("ascii"))
            return
        self.send_error(404, "Use /events, /status, or /prompt?text=...")

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/prompt":
            self.send_error(404, "Use POST /prompt")
            return
        length = int(self.headers.get("Content-Length", "0"))
        prompt = self.rfile.read(min(length, 4096)).decode("utf-8", "replace")
        accepted, message = self.state.submit(prompt)
        self._respond(202 if accepted else 409, "text/plain", message.encode("ascii"))

    def _respond(self, status: int, content_type: str, payload: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format_string: str, *args: object) -> None:
        print("%s - %s" % (self.log_date_time_string(), format_string % args), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="UNO Q local-Qwen terminal line server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--model-url", default=DEFAULT_MODEL_URL)
    parser.add_argument("--model-name", default="Qwen2.5-0.5B Instruct Q4_K_M")
    parser.add_argument("--model-alias", default="qwen-local")
    args = parser.parse_args()

    TerminalHandler.state = TerminalState(args.model_url, args.model_name, args.model_alias)
    threading.Thread(target=keyboard_loop, args=(TerminalHandler.state,), daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), TerminalHandler)
    print(f"Serving terminal events at http://{args.host}:{args.port}/events")
    server.serve_forever()


if __name__ == "__main__":
    main()
