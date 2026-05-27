#!/usr/bin/env python3
"""Minimal HTTP RGB565LE frame source for an Arduino GIGA Display receiver."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
import time


WIDTH = 400
HEIGHT = 240
PIXEL_BYTES = 2


def rgb565(r: int, g: int, b: int) -> int:
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def build_color_bars() -> bytes:
    frame = bytearray(WIDTH * HEIGHT * PIXEL_BYTES)
    bar_width = WIDTH // 8
    colors = (
        rgb565(255, 255, 255),
        rgb565(255, 255, 0),
        rgb565(0, 255, 255),
        rgb565(0, 255, 0),
        rgb565(255, 0, 255),
        rgb565(255, 0, 0),
        rgb565(0, 0, 255),
        rgb565(0, 0, 0),
    )

    for y in range(HEIGHT):
        row_start = y * WIDTH * PIXEL_BYTES
        for x in range(WIDTH):
            color = colors[min(x // bar_width, len(colors) - 1)]
            offset = row_start + (x * PIXEL_BYTES)
            frame[offset] = color & 0xFF
            frame[offset + 1] = color >> 8

    return bytes(frame)


BASE_FRAME = build_color_bars()
SWEEP_PIXEL = rgb565(255, 128, 0).to_bytes(2, "little")


def generate_frame(sequence: int) -> bytes:
    """Overlay moving lines on a cached color-bar frame."""
    frame = bytearray(BASE_FRAME)
    sweep_x = (sequence * 13) % WIDTH
    sweep_y = (sequence * 7) % HEIGHT

    for y in range(HEIGHT):
        for x in range(max(0, sweep_x - 3), min(WIDTH, sweep_x + 4)):
            offset = ((y * WIDTH) + x) * PIXEL_BYTES
            frame[offset : offset + PIXEL_BYTES] = SWEEP_PIXEL

    for y in range(max(0, sweep_y - 2), min(HEIGHT, sweep_y + 3)):
        offset = y * WIDTH * PIXEL_BYTES
        frame[offset : offset + (WIDTH * PIXEL_BYTES)] = SWEEP_PIXEL * WIDTH

    return bytes(frame)


class FrameHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    sequence = 0
    started_at = time.monotonic()

    def do_GET(self) -> None:
        if self.path == "/frame.rgb565":
            FrameHandler.sequence += 1
            frame = generate_frame(FrameHandler.sequence)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(frame)))
            self.send_header("X-Frame-Width", str(WIDTH))
            self.send_header("X-Frame-Height", str(HEIGHT))
            self.send_header("X-Pixel-Format", "RGB565LE")
            self.end_headers()
            try:
                self.wfile.write(frame)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return

        if self.path == "/status":
            status = {
                "ok": True,
                "width": WIDTH,
                "height": HEIGHT,
                "pixel_format": "RGB565LE",
                "frames_served": FrameHandler.sequence,
                "uptime_seconds": round(time.monotonic() - FrameHandler.started_at, 1),
            }
            payload = json.dumps(status).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        self.send_error(404, "Use /frame.rgb565 or /status")

    def log_message(self, format_string: str, *args: object) -> None:
        print("%s - %s" % (self.log_date_time_string(), format_string % args), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="UNO Q RGB565 HTTP frame source")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), FrameHandler)
    print(f"Serving {WIDTH}x{HEIGHT} RGB565LE frames at http://{args.host}:{args.port}/frame.rgb565")
    server.serve_forever()


if __name__ == "__main__":
    main()
