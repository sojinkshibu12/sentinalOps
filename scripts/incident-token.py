#!/usr/bin/env python3
"""Log in via Keycloak. Only the resulting access token goes to stdout."""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import sys
import time
from keycloak_login import Login

os.chdir(Path(__file__).resolve().parents[1])
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--realm", choices=["sentinelops", "sentinelops-lab"], default="sentinelops")
login = Login(parser.parse_args().realm)


class Callback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log authorization codes.

    def do_GET(self):
        try:
            token = login.exchange("http://127.0.0.1:8765" + self.path)
        except (ValueError, OSError):
            self.send_error(400, "Invalid login response")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Signed in. Return to the terminal.")
        self.server.token = token


with HTTPServer(("127.0.0.1", 8765), Callback) as server:
    server.token = None
    print("Open this link in your browser to sign in:\n" + login.url, file=sys.stderr)
    deadline = time.monotonic() + 180
    while not server.token and time.monotonic() < deadline:
        server.timeout = max(0, deadline - time.monotonic())
        server.handle_request()
    if not server.token:
        sys.exit("Login timed out")
    print(server.token)
