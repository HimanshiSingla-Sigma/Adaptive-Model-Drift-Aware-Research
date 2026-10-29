"""Test-only helper for suites written before decision U10 (gated bootstrap, 2026-10-29).

Those suites exercise monitoring, decision and lifecycle logic on deliberately synthetic training data
whose labels are often pure noise, so their first model cannot beat the majority-class baseline and the
bootstrap gate (correctly) refuses to make it champion. For those suites only, the gate still computes
its real statistics but is forced to pass, and the result is flagged ``bypassed_for_test``. The gate itself
is tested without any bypass in tests/integration/test_bootstrap_gate_u10.py. Production code has no bypass.
"""

from __future__ import annotations
from typing import Any, Dict
from unittest import mock

from amda.services import candidate_evaluation_policy as _cep

_patcher = None


def _passing_gate(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    result = _cep.evaluate_bootstrap_gate(*args, **kwargs)
    return {**result, "passed": True, "bypassed_for_test": True}


def enable() -> None:
    global _patcher
    _patcher = mock.patch("amda.agents.automl_pipeline.evaluate_bootstrap_gate", side_effect=_passing_gate)
    _patcher.start()


def disable() -> None:
    global _patcher
    if _patcher is not None:
        _patcher.stop()
        _patcher = None
