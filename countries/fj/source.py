"""Fiji: the service of laws.gov.fj answers with one JSON object that holds the Constitution three times, as PDFs written in
base64 (English, iTaukei and Hindi). The document of the act is the English PDF, byte for byte."""
import base64
import json


def _english(data):
    return base64.b64decode(json.loads(data)["English_PDFFile"])


def documents(act, fetch):
    yield {"doc": fetch(act["url"], fresh=True, only=_english), "holds": "today"}
