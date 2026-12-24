#!/usr/bin/env python3
"""Add the PKCE client to existing local Keycloak realms, leaving other clients unchanged."""
import json
import subprocess
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

root = Path(__file__).resolve().parents[1]
port = subprocess.check_output(["docker","compose","port","keycloak","8080"],cwd=root,text=True).strip().split(":")[-1]
origin = f"http://127.0.0.1:{int(port)}"
form = urlencode({"username":"bootstrap","password":(root/".secrets/keycloak-root").read_text().strip(),
                  "grant_type":"password","client_id":"admin-cli"}).encode()
with urlopen(origin+"/realms/master/protocol/openid-connect/token",form,timeout=10) as r:
    token = json.load(r)["access_token"]
headers = {"Authorization":f"Bearer {token}","Content-Type":"application/json"}
template = (root/"infrastructure/docker/keycloak/realm.json").read_text()
for i, realm in enumerate(["sentinelops","sentinelops-lab"],1):
    endpoint=f"{origin}/admin/realms/{realm}/clients"
    with urlopen(Request(endpoint+"?clientId=sentinelops-web",headers=headers),timeout=10) as r:
        if json.load(r):
            print(realm,"web client already registered")
            continue
    config=json.loads(template.replace("TENANT_UUID",f"00000000-0000-4000-8000-{i:012d}"))
    client=next(c for c in config["clients"] if c["clientId"]=="sentinelops-web")
    with urlopen(Request(endpoint,data=json.dumps(client).encode(),headers=headers),timeout=10):
        print(realm,"web client created")
