"""The source of a country that has no `source.py`: each act is one document, at one address (`url`), always today's text."""


def documents(act, fetch):
    yield {"doc": fetch(act["url"], fresh=True), "holds": "today"}
