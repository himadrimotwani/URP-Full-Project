"""Tests for the headline DB capabilities: restart-restore and per-game
settings isolation. Run from backend with:
    python -m unittest discover -s tests -t . -v
"""

import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import game
from app.services import config_store
from app.db import repositories as repo
from app.db.session import SessionLocal
from app.schemas import EconomicParamsData

from tests._db import reset_db, seed_game_session


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        reset_db()
        app = FastAPI()
        app.include_router(game.router)
        self.api = self.enterContext(TestClient(app))

    def test_game_state_survives_a_reload(self):
        seed_game_session(
            "g1",
            contract_remaining_rounds=3, contract_length=3,
            contract_wholesale_price=20, contract_buyback_price=5,
            historical_demands=[100],
        )
        r = self.api.post("/game/order", json={"session_id": "g1", "order_quantity": 100})
        self.assertEqual(r.status_code, 200, r.text)

        # Simulate a server restart: build a brand-new state from the DB.
        with SessionLocal() as db:
            st = repo.load_game_state(db, "g1")
        self.assertIsNotNone(st)
        self.assertEqual(st.round_number, 2)            # advanced past round 1
        self.assertEqual(len(st.round_summaries), 1)    # the placed order persisted
        self.assertEqual(st.contract.remaining_rounds, 2)

    def test_instructor_edit_does_not_change_a_running_game(self):
        # This game snapshotted retail_price = 100 at start.
        seed_game_session(
            "g1",
            contract_remaining_rounds=3, contract_length=3,
            contract_wholesale_price=20, contract_buyback_price=5,
            historical_demands=[100],
            econ_retail_price=100.0,
        )

        # Instructor changes the GLOBAL retail price to 1.0 mid-game.
        with SessionLocal() as db:
            config_store.update_economic_config(
                db,
                economic_params=EconomicParamsData(
                    retail_price=1.0, buyer_salvage_value=5.0, supplier_salvage_value=15.0,
                    supplier_cost=15.0, return_shipping_buyer=2.0, return_handling_supplier=1.0,
                ),
                history=None, changed_by=None,
            )

        r = self.api.post("/game/order", json={"session_id": "g1", "order_quantity": 100})
        self.assertEqual(r.status_code, 200, r.text)
        # Demand is a single-value bootstrap [100], so sales = 100.
        # Snapshot retail_price (100) must be used, NOT the new global (1).
        self.assertEqual(r.json()["round_output"]["retail_revenue"], 100.0 * 100)


if __name__ == "__main__":
    unittest.main()
