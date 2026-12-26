#!/usr/bin/env python3
"""Exercise the local realm's login form with generated development identities."""
import http.cookiejar
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen, build_opener, HTTPCookieProcessor, HTTPRedirectHandler
from keycloak_login import Login, keycloak_url


class Form(HTMLParser):
    action = None

    def handle_starttag(self, tag, attrs):
        if tag == "form" and dict(attrs).get("id") == "kc-form-login":
            self.action = dict(attrs)["action"]


class StopRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def authenticate(realm, user, *, lab=False):
    login = Login(realm, lab=lab)
    # Match browser handling of Secure cookies on the fixed loopback origin.
    policy = http.cookiejar.DefaultCookiePolicy(secure_protocols=("http", "https"))
    browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar(policy)), StopRedirect())
    form = Form()
    with browser.open(login.url, timeout=15) as response:
        form.feed(response.read().decode())
    if not form.action or not form.action.startswith(login.issuer + "/login-actions/"):
        raise ValueError("Expected local Keycloak login form")
    password = Path(f".secrets/{realm}-{user}").read_text().strip()
    try:
        browser.open(form.action, urlencode({"username": user, "password": password}).encode(), timeout=15)
    except HTTPError as redirect:
        if redirect.code not in (302, 303):
            raise
        return login.exchange(redirect.headers["Location"])
    raise ValueError(f"Login failed for local {realm}/{user}")


def check_user_access(token, realm, permitted):
    endpoint = f"{keycloak_url()}/admin/realms/{realm}/users/count"
    request = Request(endpoint, headers={"Authorization": f"Bearer {token}"})
    try:
        with urlopen(request, timeout=15) as response:
            if not permitted or response.status != 200:
                raise AssertionError("Unexpected Keycloak user access")
    except HTTPError as error:
        if permitted or error.code not in (401, 403, 404):
            raise


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    for realm in ["sentinelops", "sentinelops-lab"]:
        for user in ["admin", "engineer", "viewer"]:
            token = authenticate(realm, user)
            check_user_access(token, realm, user == "admin")
            if realm == "sentinelops" and user == "admin":
                check_user_access(token, "sentinelops-lab", False)
            (directory / f"{realm}-{user}").write_text(token)
            print(f"Login passed for {realm}/{user}")
