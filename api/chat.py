"""POST /api/chat - "Talk to your plant" (can never water or change settings).
Vercel runs this file as one serverless function. The logic is in backend/endpoints.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import endpoints  # noqa: E402
from backend.web import EndpointHandler  # noqa: E402


class handler(EndpointHandler):
    endpoint = staticmethod(endpoints.chat)
