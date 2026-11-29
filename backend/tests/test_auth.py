"""Auth flow tests. Run from backend with:
    python -m unittest discover -s tests -t . -v
"""

import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import routes as auth_routes

from tests._db import reset_db


class AuthTests(unittest.TestCase):
    def setUp(self):
        reset_db()
        app = FastAPI()
        app.include_router(auth_routes.router)
        self.api = self.enterContext(TestClient(app))

    def test_register_login_me_flow(self):
        r = self.api.post("/auth/register", json={
            "name": "Ada", "student_id": "S1", "section": "A", "password": "secret1",
        })
        self.assertEqual(r.status_code, 200, r.text)
        token = r.json()["token"]
        self.assertEqual(r.json()["account"]["role"], "student")
        self.assertEqual(r.json()["account"]["student_id"], "S1")

        # Duplicate student_id rejected.
        dup = self.api.post("/auth/register", json={
            "name": "Ada2", "student_id": "S1", "password": "secret1",
        })
        self.assertEqual(dup.status_code, 409)

        # Login by student_id.
        ok = self.api.post("/auth/login", json={"identifier": "S1", "password": "secret1"})
        self.assertEqual(ok.status_code, 200, ok.text)

        # Wrong password rejected.
        bad = self.api.post("/auth/login", json={"identifier": "S1", "password": "nope"})
        self.assertEqual(bad.status_code, 401)

        # Authenticated profile.
        me = self.api.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["student_id"], "S1")

        # Missing token -> 401.
        self.assertEqual(self.api.get("/auth/me").status_code, 401)

    def test_instructor_code_grants_instructor_role(self):
        r = self.api.post("/auth/register", json={
            "name": "Prof", "email": "prof@example.edu", "password": "secret1",
            "instructor_code": "test-instructor-code",
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["account"]["role"], "instructor")

    def test_password_too_short_is_422(self):
        r = self.api.post("/auth/register", json={
            "name": "Ada", "student_id": "S2", "password": "123",
        })
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
