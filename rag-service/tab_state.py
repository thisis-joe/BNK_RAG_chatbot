"""Keep browser consultations entirely in the current tab between requests."""
from base64 import urlsafe_b64encode, urlsafe_b64decode
from dataclasses import asdict
import hmac
import json
import secrets

from dialog_state import Consultation, Fact


# Single local worker, process lifetime. This is an integrity tag, not encryption.
_KEY = secrets.token_bytes(32)
MAX_TOKEN = 524288


def seal(state, session_id):
    if not state.turn:
        return ""
    payload = json.dumps([session_id, asdict(state)], ensure_ascii=False, separators=(",", ":")).encode()
    tag = hmac.digest(_KEY, payload, "sha256")
    return urlsafe_b64encode(tag + payload).decode("ascii")


def restore(token, session_id, bank):
    if not session_id or len(token) > MAX_TOKEN:
        raise ValueError("invalid tab")
    if not token:
        return Consultation(bank)
    data = urlsafe_b64decode(token)
    tag, payload = data[:32], data[32:]
    if not hmac.compare_digest(tag, hmac.digest(_KEY, payload, "sha256")):
        raise ValueError("unrecognized tab")
    bound, saved = json.loads(payload)
    if session_id != bound or bank != saved["bank"]:
        raise ValueError("different consultation")
    saved["facts"] = {key: Fact(**fact) for key, fact in saved["facts"].items()}
    return Consultation(**saved)
