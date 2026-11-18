"""Declarative shared HT comparison contract; no array or event dependencies."""
import hashlib
import json
from pathlib import Path

CANONICAL_PATH = Path(__file__).resolve().parents[2] / "systematics_ht/contract.json"
SPECIFICATION = json.loads(CANONICAL_PATH.read_text())
LABELS = tuple(SPECIFICATION["labels"])
HIST_KEYS = tuple("4j1b/" + label for label in LABELS)
COUNT_KEYS = ("input", "4j1b/nominal", "4j1b/pt_scale_up")
CONTRACT_SHA256 = hashlib.sha256(
    json.dumps(SPECIFICATION, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()
