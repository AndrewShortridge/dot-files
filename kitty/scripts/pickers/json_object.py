"""Untrusted JSON read without casts: every object parses to a JsonObject, which `isinstance` narrows."""

from __future__ import annotations

import json


class JsonObject(dict[str, object]):
    """A JSON object as `parse_json` builds it (json.loads' object_pairs_hook): its keys are always strings."""


def parse_json(text: str) -> object:
    """The JSON value in `text`, each object in it a JsonObject; raises json.JSONDecodeError (a ValueError)."""
    return json.loads(text, object_pairs_hook=JsonObject)
