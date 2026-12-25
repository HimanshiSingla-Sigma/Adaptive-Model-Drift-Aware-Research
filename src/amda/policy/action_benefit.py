"""Action-specific benefit (protocol_v1_1.yaml, U16).

The measured loss of the champion says how much there is to recover, not how much an action recovers. RecoveryHistory
estimates that share per action, rho_a, from the outcomes of earlier executions of the same action:

    rho_a = clip((m0 * tau + sum_i w_i g_i) / (m0 * tau + sum_i w_i p_i), 0, 1),   w_i = gamma ** age_i

p_i is the benefit predicted when execution i was decided, g_i the macro-F1 gain its candidate showed over the previous
champion on the following labelled batch. With no outcomes rho_a = 1, which is the unscaled U3 rule.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

ADAPTATIONS = ("REUSE", "UPDATE", "RETRAIN")


@dataclass
class RecoveryHistory:
    prior_strength: float = 1.0      # m0, in units of tau
    decay: float = 0.98              # gamma, per batch
    tau: float = 0.10                # tau_perf_severe
    outcomes: Dict[str, List[Tuple[int, float, float]]] = field(default_factory=lambda: {a: [] for a in ADAPTATIONS})

    def record(self, action: str, observed_at: int, predicted: float, realised: float) -> None:
        """Adds one outcome. observed_at is the batch whose labels gave `realised`. Predictions <= 0 carry no
        information about a recovered share and are ignored."""
        if predicted > 0:
            self.outcomes[action].append((int(observed_at), float(predicted), float(realised)))

    def fraction(self, action: str, now: int) -> float:
        """rho for a decision at batch `now`, from outcomes observed no later than `now`."""
        num = den = self.prior_strength * self.tau
        for t, predicted, realised in self.outcomes[action]:
            if t <= now:
                w = self.decay ** (now - t)
                num += w * realised
                den += w * predicted
        return min(1.0, max(0.0, num / den)) if den > 0 else 1.0

    def fractions(self, now: int) -> Tuple[Tuple[str, float], ...]:
        return tuple((a, round(self.fraction(a, now), 6)) for a in ADAPTATIONS)
