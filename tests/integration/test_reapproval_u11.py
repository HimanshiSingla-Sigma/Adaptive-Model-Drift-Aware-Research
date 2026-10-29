"""U11: re-approval semantics for adaptation executions.

- REJECTED is final for a decision: approving it afterwards returns 409 DECISION_REJECTED and the rejection is kept.
- After a FAILED or CANCELLED attempt, approving again opens a new attempt record; earlier attempts are unchanged.
- Approving an active or succeeded attempt is idempotent.
"""

from __future__ import annotations
import unittest

from tests.integration import test_policy_v1_1_lifecycle as lifecycle

regime = lifecycle.regime


class _Helpers(lifecycle.TestPolicyV11Lifecycle):
    """Reuses the lifecycle fixtures and helpers without re-running their scenarios
    (imported as a module so unittest does not collect the scenarios a second time)."""


for _name in [n for n in vars(lifecycle.TestPolicyV11Lifecycle) if n.startswith("test_")]:
    setattr(_Helpers, _name, None)


class TestReapprovalU11(_Helpers):
    def _retrain_decision(self, name: str) -> dict:
        pid = self._project(name)
        self._train(pid, regime(300, 41, inverted=False), "a_train")
        _, dec = self._monitor_and_decide(pid, regime(200, 42, inverted=True), "b_batch")
        self.assertEqual(dec["selected_action"], "RETRAIN", dec["decision_reason"])
        return dec

    def _approve(self, dec: dict):
        return self.client.post(f"/api/v1/adaptation/decisions/{dec['id']}/approve",
                                json={"expected_fingerprint": dec["evidence_fingerprint"]}, headers=self.h)

    def _reject(self, dec: dict, reason: str = "Not now"):
        return self.client.post(f"/api/v1/adaptation/decisions/{dec['id']}/reject",
                                json={"rejection_reason": reason, "expected_fingerprint": dec["evidence_fingerprint"]},
                                headers=self.h)

    def _force_failed(self, execution_id: str) -> None:
        self.assertTrue(self.repo.atomic_transition_adaptation_execution_status(execution_id, "APPROVED", "RUNNING"))
        self.assertTrue(self.repo.atomic_transition_adaptation_execution_status(
            execution_id, "RUNNING", "FAILED", {"error_details": "synthetic failure for U11 test"}))

    def test_rejection_is_final(self):
        dec = self._retrain_decision("u11 reject final")
        rej = self._reject(dec, "Operator judged the shift seasonal")
        self.assertEqual(rej.status_code, 200, rej.text)
        res = self._approve(dec)
        self.assertEqual(res.status_code, 409, res.text)
        self.assertIn("DECISION_REJECTED", res.text)
        stored = self.repo.get_by_id("adaptation_executions", rej.json()["id"])
        self.assertEqual(stored["status"], "REJECTED")
        self.assertEqual(stored["rejection_reason"], "Operator judged the shift seasonal")
        # Rejecting again is idempotent and does not create another record
        again = self._reject(dec, "second reason")
        self.assertEqual(again.json()["id"], rej.json()["id"])
        self.assertEqual(self.repo.get_by_id("adaptation_executions", rej.json()["id"])["rejection_reason"],
                         "Operator judged the shift seasonal")

    def test_repeat_approval_is_idempotent(self):
        dec = self._retrain_decision("u11 idempotent")
        first, second = self._approve(dec), self._approve(dec)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["id"], second.json()["id"])

    def test_cancelled_attempt_can_be_retried_as_new_attempt(self):
        dec = self._retrain_decision("u11 cancel retry")
        first = self._approve(dec).json()
        cancel = self.client.post(f"/api/v1/adaptation/executions/{first['id']}/cancel", headers=self.h)
        self.assertEqual(cancel.status_code, 200, cancel.text)

        second = self._approve(dec)
        self.assertEqual(second.status_code, 200, second.text)
        second = second.json()
        self.assertNotEqual(second["id"], first["id"])
        self.assertEqual(second["status"], "APPROVED")
        self.assertTrue(second["idempotency_key"].endswith("_attempt2"))
        self.assertEqual(self.repo.get_by_id("adaptation_executions", first["id"])["status"], "CANCELLED")
        events = self.repo.list_adaptation_audit_events(second["id"])
        approved = [e for e in events if e["event_type"] == "APPROVED"][0]["payload"]
        self.assertEqual((approved["attempt"], approved["previous_execution_id"]), (2, first["id"]))

        plan = self.client.get(f"/api/v1/adaptation/decisions/{dec['id']}/plan", headers=self.h).json()
        self.assertEqual((plan["execution_attempt"], plan["existing_execution_id"]), (2, second["id"]))

        job = self.client.post("/api/v1/adaptation/executions/start",
                               json={"execution_id": second["id"]}, headers=self.h).json()
        self.assertEqual(job["status"], "SUCCEEDED", job.get("error_details"))

    def test_failed_attempt_retry_and_rejection_after_failure(self):
        dec = self._retrain_decision("u11 failed retry")
        first = self._approve(dec).json()
        self._force_failed(first["id"])

        second = self._approve(dec).json()
        self.assertNotEqual(second["id"], first["id"], "A FAILED record is never returned as a fresh approval")
        self.assertEqual(second["status"], "APPROVED")
        self._force_failed(second["id"])

        rej = self._reject(dec, "Giving up after two failures")
        self.assertEqual(rej.status_code, 200, rej.text)
        self.assertEqual(rej.json()["status"], "REJECTED")
        self.assertTrue(rej.json()["idempotency_key"].endswith("_attempt3"))
        for earlier in (first, second):
            self.assertEqual(self.repo.get_by_id("adaptation_executions", earlier["id"])["status"], "FAILED")
        self.assertEqual(self._approve(dec).status_code, 409)


if __name__ == "__main__":
    unittest.main()
