"""Dozvole za HC/CUA: po aplikaciji, po verbu, plus loop guard.

Zasto: `GAMACUA_ALLOW_ACTIONS=1` je bilo sve-ili-ništa — kad je uključeno, agent može kucati u
bilo koji prozor, uključujući terminal i browser sa sesijom. Ovo je fail-closed sloj ispred
runnera: korak koji nije dozvoljen se ne šalje, a razlog se vraća u izlazu.

Pravilo reda (prvo koje padne presuđuje):
  1. deny_verbs        — nikad (npr. shell, run)
  2. allow_verbs       — ako je lista data, samo ono što je u njoj
  3. deny_apps         — po procesu/aplikaciji
  4. allow_apps        — ako je lista data, samo te aplikacije
  5. loop guard        — isti (verb, args) max_repeat puta zaredom
  6. inače             — dozvoljeno

Nema mreže, nema stanja na disku, nema skrivenih defaulta: sve se predaje kroz Policy.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

READ_VERBS = ("observe", "verify", "screenshot", "receipts_tail", "receipts_verify", "wait")


class Policy:
    def __init__(
        self,
        *,
        allow_verbs: Optional[List[str]] = None,
        deny_verbs: Optional[List[str]] = None,
        allow_apps: Optional[List[str]] = None,
        deny_apps: Optional[List[str]] = None,
        max_repeat: int = 3,
    ):
        self.allow_verbs = [v.lower() for v in allow_verbs] if allow_verbs else None
        self.deny_verbs = [v.lower() for v in (deny_verbs or ["shell", "run"])]
        self.allow_apps = [a.lower() for a in allow_apps] if allow_apps else None
        self.deny_apps = [a.lower() for a in (deny_apps or [])]
        self.max_repeat = max(1, int(max_repeat))
        self._last: Optional[str] = None
        self._streak = 0

    # --- provjera jednog koraka ---
    def check(self, step: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ctx = context or {}
        verb = str(step.get("verb") or "").lower()
        app = str(ctx.get("app") or "").lower()

        if verb in self.deny_verbs:
            return {"allow": False, "reason": "verb_denied", "detail": verb}
        if self.allow_verbs is not None and verb not in self.allow_verbs:
            return {"allow": False, "reason": "verb_not_allowed", "detail": verb}
        if app and app in self.deny_apps:
            return {"allow": False, "reason": "app_denied", "detail": app}
        if self.allow_apps is not None and app not in self.allow_apps:
            # FAIL_CLOSED_V1: prazan/unknown app ne smije zaobići allow_apps (ranije: `and app`)
            return {"allow": False, "reason": "app_not_allowed", "detail": app or "unknown"}

        key = self._key(step)
        if key == self._last:
            self._streak += 1
        else:
            self._last, self._streak = key, 1
        if self._streak >= self.max_repeat:
            return {"allow": False, "reason": "repeated_action", "detail": self._streak}
        return {"allow": True, "reason": None}

    @staticmethod
    def _key(step: Dict[str, Any]) -> str:
        args = {k: v for k, v in step.items() if k != "risk"}
        return json.dumps(args, sort_keys=True, ensure_ascii=False)

    def would_change_state(self, step: Dict[str, Any]) -> bool:
        """Je li korak akcija (mijenja ekran) ili samo čitanje."""
        return str(step.get("verb") or "").lower() not in READ_VERBS
