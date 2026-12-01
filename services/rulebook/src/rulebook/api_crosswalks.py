"""Crosswalks between frameworks (read-only): which control of one framework relates to
which check of another, how, and whether both are in the stored catalogs. The documents
are OSCAL 1.1.3 profiles (data/frameworks/crosswalks, scripts/crosswalk.py); a second
framework's catalog is imported like any other (golden-set CSV -> POST /catalogs)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from govhub_shared import OSCAL_NS
from govhub_shared.oscal import iter_controls
from rulebook import store
from rulebook.access import read_shared
from rulebook.config import get_settings
from rulebook.deps import scoped_session

router = APIRouter(prefix="/crosswalks", tags=["crosswalks"], dependencies=[Depends(read_shared)])
SessionDep = Annotated[Session, Depends(scoped_session)]


def _meta(doc: dict[str, Any], name: str) -> str | None:
    for prop in doc["profile"]["metadata"].get("props", []):
        if prop.get("ns") == OSCAL_NS and prop["name"] == name:
            return str(prop["value"])
    return None


def _stored_ids(session: Session, catalog: str) -> set[str] | None:
    try:
        version = store.latest_version(session, catalog, "en")
        doc = store.get_version(session, catalog, version, "en").document
    except store.NotFoundError:
        return None
    return {c.id for c in iter_controls(doc)}


def view(session: Session, name: str, doc: dict[str, Any]) -> dict[str, Any]:
    source, target = _meta(doc, "crosswalk-source"), _meta(doc, "crosswalk-target")
    source_ids = _stored_ids(session, source) if source else None
    target_ids = _stored_ids(session, target) if target else None
    mappings = []
    for alter in doc["profile"]["modify"]["alters"]:
        for add in alter.get("adds", []):
            for prop in add.get("props", []):
                if prop.get("ns") != OSCAL_NS or prop["name"] != "crosswalk":
                    continue
                control = prop["value"].split(":", 1)[1]
                status, _, why = prop.get("remarks", "").partition(": ")
                mappings.append(
                    {
                        "source_control": control,
                        "target_control": alter["control-id"],
                        "relationship": prop.get("class"),
                        "status": status,
                        "why": why,
                        "source_stored": source_ids is not None and control in source_ids,
                        "target_stored": target_ids is not None
                        and alter["control-id"] in target_ids,
                    }
                )
    return {
        "name": name,
        "title": doc["profile"]["metadata"]["title"],
        "source": source,
        "target": target,
        "status": _meta(doc, "crosswalk-status"),
        "source_catalog_stored": source_ids is not None,
        "target_catalog_stored": target_ids is not None,
        "mappings": mappings,
    }


def _documents() -> dict[str, dict[str, Any]]:
    folder = Path(get_settings().crosswalk_dir)
    return {p.stem: json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))}


@router.get("")
def list_crosswalks(session: SessionDep) -> dict[str, Any]:
    return {"crosswalks": [view(session, n, d) for n, d in _documents().items()]}


@router.get("/{name}")
def get_crosswalk(name: str, session: SessionDep) -> dict[str, Any]:
    docs = _documents()
    if name not in docs:
        raise HTTPException(404, f"crosswalk {name} not found")
    return {**view(session, name, docs[name]), "document": docs[name]}
