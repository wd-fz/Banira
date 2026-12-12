"""Explicit owner coverage contract shared by business admission and CI."""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path


@dataclass(frozen=True)
class BusinessCapability:
    role: str
    method: str
    path: str
    endpoint: str
    reauth: bool


@cache
def business_capabilities():
    catalog = json.loads(Path(__file__).with_name("operations_capabilities.json").read_bytes())
    if catalog["schemaVersion"] != 1:
        raise RuntimeError("Unsupported Operations capability catalog")
    return tuple(BusinessCapability(**entry) for entry in catalog["api"])
