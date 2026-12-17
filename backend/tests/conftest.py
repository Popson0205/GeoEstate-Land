"""Tests run against a real PostgreSQL with PostGIS (a land_test database), and a stand-in Geohub that signs real
GeoEstate ID tokens with its own Ed25519 key."""
import base64
import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

env_file = Path(__file__).resolve().parent.parent / ".env.test"
if env_file.exists():
    for line in env_file.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

from fastapi.testclient import TestClient  # noqa: E402

from app import identity  # noqa: E402
from app.config import settings  # noqa: E402
from app.geoestate_id import GeoEstateID  # noqa: E402
from app.main import app  # noqa: E402

KEY = Ed25519PrivateKey.generate()
KID = "test-key"


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class FakeGeohub:
    """Answers /api/id/*: the key, codes and refresh tokens it issued, and the apps list."""
    def __init__(self):
        self.codes: dict[str, dict] = {}
        self.refresh: dict[str, dict] = {}
        self.calls: list[str] = []
        self.no_product_on_refresh = False
        self.projects: list[dict] = []           # /id/data: the field data the person can open
        self.features: dict[str, dict] = {}
        self.invites: list[dict] = []
        self.mail_off = False

    def claims(self, role="owner", org="Lagos Lands Bureau", org_id=None, status="active", features=None, limits=None, staff=None,
               name="Ade Registrar"):
        return {"sub": str(uuid.uuid4()), "email": f"{uuid.uuid4().hex[:6]}@lands.example", "name": name, "mfa": True,
                "org": {"id": org_id or ORG, "name": org, "slug": "lands", "role": role},
                "product": {"id": "land", "name": "Land Registry", "plan": "advanced", "plan_name": "Land Registry Advanced",
                            "licence_kind": "paid", "status": status, "status_name": status.title(), "subscription_ends": "2027-11-04",
                            "grace_ends": "2027-11-18", "features": features if features is not None else ["parcels", "titles"],
                            "limits": limits or {}},
                "staff_role": staff}

    def token(self, claims: dict, minutes: int = 15, aud: str = "land") -> str:
        now = int(time.time())
        return jwt.encode({**claims, "aud": aud, "iss": settings.geohub_url, "typ": "geoestate-id", "iat": now,
                           "exp": now + minutes * 60}, KEY, algorithm="EdDSA", headers={"kid": KID})

    def tokens(self, claims: dict) -> dict:
        rt = uuid.uuid4().hex
        self.refresh[rt] = claims
        return {"access_token": self.token(claims), "refresh_token": rt, "expires_in": 900, "token_type": "Bearer", "user": claims}

    def handle(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path.removeprefix("/api")
        self.calls.append(path)
        if path == "/id/jwks":
            raw = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            return httpx.Response(200, json={"keys": [{"kty": "OKP", "crv": "Ed25519", "x": b64(raw), "kid": KID, "alg": "EdDSA"}]})
        if path == "/id/token":
            f = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            if f.get("client_secret") != settings.id_secret:
                return httpx.Response(401, json={"detail": "The app's secret is not right.", "code": "invalid_client"})
            if f["grant_type"] == "authorization_code":
                c = self.codes.pop(f["code"], None)
                if not c:
                    return httpx.Response(400, json={"detail": "That code is not valid.", "code": "invalid_grant"})
                return httpx.Response(200, json=self.tokens(c))
            c = self.refresh.pop(f["refresh_token"], None)
            if not c:
                return httpx.Response(400, json={"detail": "That refresh token was already used. Sign in again.", "code": "invalid_grant"})
            if self.no_product_on_refresh:
                return httpx.Response(403, json={"detail": "Lagos Lands Bureau does not have Land Registry.", "code": "no_product"})
            return httpx.Response(200, json=self.tokens(c))
        if path.startswith("/id/data/"):
            if not req.headers.get("authorization", "").startswith("Bearer "):
                return httpx.Response(401, json={"detail": "Send the access token."})
            rest = path.removeprefix("/id/data/")
            if rest == "projects":
                return httpx.Response(200, json=self.projects)
            if rest.startswith("features/"):
                f = self.features.get(rest.split("/")[1])
                return httpx.Response(200, json=f) if f else httpx.Response(404, json={"detail": "Feature not found.", "code": "not_found"})
            if rest.endswith("/features"):
                form = rest.split("/")[1]
                q = {k: v[0] for k, v in parse_qs(req.url.query.decode()).items()}
                rows = sorted((f for f in self.features.values() if f["form_id"] == form and f["seq"] > int(q.get("after", 0))
                               and (not q.get("status") or f["status"] == q["status"])), key=lambda f: f["seq"])
                lim = int(q.get("limit", 200))
                return httpx.Response(200, json={"features": rows[:lim], "next": rows[lim - 1]["seq"] if len(rows) > lim else None})
        if path == "/id/invite":
            b = json.loads(req.content)
            self.invites.append(b)
            if b.get("client_secret") != settings.id_secret:
                return httpx.Response(401, json={"detail": "The app's secret is not right.", "code": "invalid_client"})
            return httpx.Response(200, json={"sent": not self.mail_off, "link": f"{settings.app_url}/portal"})
        if path == "/id/revoke":
            return httpx.Response(200, json={"revoked": True})
        if path == "/id/apps":
            return httpx.Response(200, json=[{"product": "hub", "name": "Geohub", "status": "active", "url": settings.geohub_url, "current": False},
                                             {"product": "land", "name": "Land Registry", "status": "active", "url": settings.app_url, "current": True}])
        return httpx.Response(404, json={"detail": "Not found."})


ORG = str(uuid.uuid4())
HUB = FakeGeohub()


@pytest.fixture(scope="session")
def client():
    identity.gid = GeoEstateID(geohub=settings.geohub_url, api=settings.geohub_api, client_id="land", client_secret=settings.id_secret,
                               transport=httpx.MockTransport(HUB.handle))
    import psycopg
    with psycopg.connect(settings.database_url, autocommit=True) as c:
        c.execute(f'DROP SCHEMA IF EXISTS "{settings.db_schema}" CASCADE')
    with TestClient(app) as c:
        yield c


class Person:
    """Someone signed in to Land Registry (their tokens in the cookies), sending changes from the app's own pages."""
    def __init__(self, client, **claims):
        self.c = client
        self.claims = HUB.claims(**claims)
        t = HUB.tokens(self.claims)
        self.cookies = {identity.AT: t["access_token"], identity.RT: t["refresh_token"]}

    def _go(self, method, url, **kw):
        self.c.cookies.clear()
        for k, v in self.cookies.items():
            self.c.cookies.set(k, v)
        r = self.c.request(method, url, headers={"X-GeoEstate": "1", **kw.pop("headers", {})}, **kw)
        for k in (identity.AT, identity.RT):                 # keep refreshed tokens, as a browser would
            if k in r.cookies:
                self.cookies[k] = r.cookies[k]
        return r

    def get(self, url, **kw): return self._go("GET", url, **kw)
    def post(self, url, **kw): return self._go("POST", url, **kw)
    def put(self, url, **kw): return self._go("PUT", url, **kw)
    def patch(self, url, **kw): return self._go("PATCH", url, **kw)
    def delete(self, url, **kw): return self._go("DELETE", url, **kw)


@pytest.fixture
def person(client):
    def make(**claims):
        return Person(client, **claims)
    return make
