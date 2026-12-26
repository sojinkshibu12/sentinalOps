"""Authorization code with PKCE for the local SentinelOps CLI."""
import base64
import hashlib
import json
import secrets
import subprocess
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

CALLBACK = "http://127.0.0.1:8765/callback"
CLIENT = "sentinelops-cli"


def keycloak_url():
    port = subprocess.check_output(["docker", "compose", "port", "keycloak", "8080"],
                                   text=True).strip().split(":")[-1]
    return f"http://127.0.0.1:{int(port)}"


class Login:
    def __init__(self, realm, *, lab=False):
        self.origin = "https://127.0.0.1:8443" if lab else keycloak_url()
        self.issuer = f"{self.origin}/realms/{realm}"
        self.endpoint = self.issuer + "/protocol/openid-connect"
        self.state = secrets.token_urlsafe(32)
        self.verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(self.verifier.encode()).digest()
        self.url = self.endpoint + "/auth?" + urlencode({
            "client_id": CLIENT, "redirect_uri": CALLBACK, "response_type": "code",
            "scope": "openid", "state": self.state, "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        })

    def exchange(self, redirect):
        url = urlsplit(redirect)
        params = parse_qs(url.query)
        if (url._replace(query="").geturl() != CALLBACK or params.get("state") != [self.state]
                or params.get("iss") != [self.issuer] or "code" not in params):
            raise ValueError("Invalid Keycloak callback")
        data = urlencode({"grant_type": "authorization_code", "client_id": CLIENT,
                          "redirect_uri": CALLBACK, "code": params["code"][0],
                          "code_verifier": self.verifier}).encode()
        with urlopen(self.endpoint + "/token", data, timeout=15) as response:
            return json.load(response)["access_token"]
