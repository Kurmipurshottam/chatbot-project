"""
Rasa NLU integration for SupportBot AI.
=========================================

Connects to a running Rasa server to perform intent detection and
optionally retrieve dialog-managed responses.

Rasa REST endpoints used
------------------------
GET  /                         – health / version check
POST /model/parse              – NLU only: intent name + confidence + entities
POST /webhooks/rest/webhook    – full dialog: intent → Rasa-managed reply

Response strategy
-----------------
1. Call POST /model/parse  to detect the intent + confidence.
2. Look up the linked response for that intent in the local Django database.
3. If no local response exists for the Rasa intent, call
   POST /webhooks/rest/webhook to get Rasa's own dialog response.
4. If any Rasa call fails, the exception propagates to the caller — no fallback.

Rasa setup (quick guide)
-------------------------
1. Install Rasa: pip install rasa
2. Initialise a project: rasa init
3. Edit nlu.yml — add training examples that match the Intent names
   defined in the SupportBot admin panel (e.g. order_tracking, refund_request).
4. Train: rasa train
5. Start the server: rasa run --enable-api --cors "*"
6. In the admin panel set Rasa Server URL (default http://localhost:5005)
   and switch NLP Provider to "Rasa NLP Server".
7. Click "Test Connection" to verify.
"""

import logging
import re

import requests as _http

logger = logging.getLogger(__name__)

# Minimum Rasa confidence score to trust the detected intent.
# Below this threshold the result is discarded and TF-IDF takes over.
DEFAULT_CONFIDENCE_THRESHOLD = 0.60


class RasaClient:
    """
    Lightweight HTTP client for the Rasa REST API.

    ``parse_nlu`` and ``get_response`` let all exceptions propagate to the
    caller. Only ``check_connection`` swallows errors (health-check use only).

    Usage::

        client = RasaClient('http://localhost:5005')

        # NLU only — best for projects that manage responses in Django
        nlu = client.parse_nlu('Where is my order?')
        # → {'intent': 'order_tracking', 'confidence': 0.97, 'entities': [...]}

        # Full dialog — Rasa generates the reply
        resp = client.get_response('Where is my order?', sender_id='user-42')
        # → {'reply': 'Let me check that for you!'}

        # Health check
        status = client.check_connection()
        # → {'ok': True, 'message': 'Connected — Rasa 3.6.4', 'version': '3.6.4'}
    """

    def __init__(self, url: str, timeout: int = 3):
        self.url = url.rstrip('/')
        self.timeout = timeout

    # ── NLU: intent detection ─────────────────────────────────────────────────

    def parse_nlu(self, text: str) -> dict:
        """
        POST /model/parse — detect intent and entities for *text*.

        Returns::

            {
              'intent':     str   – matched intent name (e.g. 'order_tracking'),
              'confidence': float – detection confidence 0–1,
              'entities':   list  – extracted entity dicts,
            }

        Raises ``requests.exceptions.ConnectionError``, ``Timeout``, or
        ``HTTPError`` if the server is unreachable or returns a non-2xx status.
        """
        resp = _http.post(
            f"{self.url}/model/parse",
            json={'text': text},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        intent_data = data.get('intent') or {}
        return {
            'intent':     intent_data.get('name', ''),
            'confidence': round(float(intent_data.get('confidence', 0.0)), 4),
            'entities':   data.get('entities', []),
        }

    # ── Dialog: full response from Rasa ──────────────────────────────────────

    def get_response(self, text: str, sender_id: str) -> dict | None:
        """
        POST /webhooks/rest/webhook — get Rasa's dialog-managed response.

        Returns ``{'reply': str}`` or ``None`` if Rasa returns no text response.
        Raises ``requests.exceptions.ConnectionError``, ``Timeout``, or
        ``HTTPError`` on failure.
        """
        resp = _http.post(
            f"{self.url}/webhooks/rest/webhook",
            json={'sender': sender_id, 'message': text},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        messages = resp.json()
        if messages and messages[0].get('text'):
            return {'reply': messages[0]['text']}
        return None

    # ── Health check ──────────────────────────────────────────────────────────

    def check_connection(self) -> dict:
        """
        GET / — probe the Rasa server and return a status dict.

        Returns::

            {
              'ok':      bool – True if the server is reachable,
              'message': str  – human-readable status,
              'version': str | None – Rasa version string if available,
            }
        """
        try:
            resp = _http.get(f"{self.url}/", timeout=self.timeout)
            if resp.status_code == 200:
                try:
                    data = resp.json()
                    version = data.get('version')
                except ValueError:
                    # Plain-text response (e.g. "Hello from Rasa: 3.6.21")
                    match = re.search(r'(\d+\.\d+[\.\d]*)', resp.text)
                    version = match.group(1) if match else None
                return {
                    'ok':      True,
                    'message': f"Connected — Rasa {version or 'server running'}",
                    'version': version,
                }
            return {
                'ok':      False,
                'message': f"HTTP {resp.status_code} from {self.url}",
                'version': None,
            }
        except _http.exceptions.ConnectionError:
            return {
                'ok':      False,
                'message': f"Connection refused at {self.url}. Is Rasa running?",
                'version': None,
            }
        except _http.exceptions.Timeout:
            return {
                'ok':      False,
                'message': f"Timeout ({self.timeout}s) — Rasa server too slow to respond.",
                'version': None,
            }
        except Exception as exc:
            return {'ok': False, 'message': str(exc), 'version': None}
