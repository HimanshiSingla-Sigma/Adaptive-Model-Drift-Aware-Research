"""Google sign-in: verified Google identity -> AMDA session, account reuse, and rejection paths.

Google's token verification is replaced by a stub; everything after it (accounts, workspace, AMDA token) is real.
"""

import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from amda.api.app import app  # noqa: E402
from amda.api.routes import auth as auth_routes  # noqa: E402

CLIENT_ID = "test-client-id.apps.googleusercontent.com"


def claims(email: str, verified: bool = True, name: str = "Test Person") -> dict:
    return {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "email": email, "email_verified": verified, "name": name}


class GoogleSignInTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.env = mock.patch.dict(os.environ, {"GOOGLE_CLIENT_ID": CLIENT_ID})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def sign_in(self, token_claims=None, error: Exception | None = None):
        def fake_verify(credential, client_ids):
            self.assertEqual(client_ids, [CLIENT_ID])
            if error:
                raise error
            return token_claims

        with mock.patch.object(auth_routes, "verify_google_credential", side_effect=fake_verify):
            return self.client.post("/api/v1/auth/google", json={"credential": "header.payload.signature"})

    def test_providers_exposes_only_the_public_client_id(self):
        res = self.client.get("/api/v1/auth/providers")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"google_client_id": CLIENT_ID})

    def test_new_google_user_gets_account_workspace_and_working_token(self):
        email = f"g-{uuid.uuid4().hex[:8]}@gmail.com"
        res = self.sign_in(claims(email, name="Grace Hopper"))
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["user"]["email"], email)
        self.assertEqual(body["user"]["display_name"], "Grace Hopper")
        self.assertEqual(body["project"]["name"], "Grace Hopper's MLOps Workspace")
        me = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["id"], body["user"]["id"])

    def test_signing_in_again_reuses_the_same_account_and_workspace(self):
        email = f"g-{uuid.uuid4().hex[:8]}@gmail.com"
        first = self.sign_in(claims(email)).json()
        second = self.sign_in(claims(email)).json()
        self.assertEqual(first["user"]["id"], second["user"]["id"])
        self.assertEqual(first["project"]["id"], second["project"]["id"])

    def test_existing_password_account_with_same_email_is_reused(self):
        email = f"p-{uuid.uuid4().hex[:8]}@gmail.com"
        signup = self.client.post("/api/v1/auth/signup", json={"email": email, "password": "Pw" + uuid.uuid4().hex + "9!", "display_name": "Pat"})
        self.assertEqual(signup.status_code, 200, signup.text)
        res = self.sign_in(claims(email))
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["user"]["id"], signup.json()["user"]["id"])
        self.assertEqual(res.json()["project"]["id"], signup.json()["project"]["id"])

    def test_google_only_account_cannot_sign_in_with_a_password(self):
        email = f"g-{uuid.uuid4().hex[:8]}@gmail.com"
        self.assertEqual(self.sign_in(claims(email)).status_code, 200)
        for guess in ("", auth_routes.GOOGLE_ONLY_PASSWORD_HASH, "password"):
            res = self.client.post("/api/v1/auth/login", json={"email": email, "password": guess})
            self.assertEqual(res.status_code, 401)

    def test_unverified_email_is_rejected(self):
        res = self.sign_in(claims(f"u-{uuid.uuid4().hex[:8]}@gmail.com", verified=False))
        self.assertEqual(res.status_code, 401)

    def test_invalid_token_is_rejected(self):
        res = self.sign_in(error=ValueError("Token has wrong audience"))
        self.assertEqual(res.status_code, 401)
        self.assertNotIn("audience", res.text)  # no verification internals leak to the client

    def test_not_configured_returns_503(self):
        with mock.patch.dict(os.environ, {"GOOGLE_CLIENT_ID": ""}):
            self.assertEqual(self.client.get("/api/v1/auth/providers").json(), {"google_client_id": None})
            res = self.client.post("/api/v1/auth/google", json={"credential": "x"})
            self.assertEqual(res.status_code, 503)

    def test_real_verifier_rejects_a_forged_token(self):
        # No stub: Google's library must refuse a token that is not signed by Google
        res = self.client.post("/api/v1/auth/google", json={"credential": "eyJhbGciOiJSUzI1NiJ9.eyJlbWFpbCI6ImFAYi5jIn0.c2ln"})
        self.assertEqual(res.status_code, 401)


if __name__ == "__main__":
    unittest.main()
