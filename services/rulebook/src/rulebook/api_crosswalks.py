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

from govhub_shared import OSCAL_NS, crosswalk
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
    links = crosswalk.links_of(doc, name)
    catalogs = sorted({x.source_catalog for x in links} | {x.target_catalog for x in links})
    stored = {c: _stored_ids(session, c) for c in catalogs}

    def is_stored(catalog: str, control: str) -> bool:
        ids = stored.get(catalog)
        return ids is not None and control in ids

    source, target = _meta(doc, "crosswalk-source"), _meta(doc, "crosswalk-target")
    return {
        "name": name,
        "title": doc["profile"]["metadata"]["title"],
        "source": source,  # one-to-one crosswalks only (None when several catalogs)
        "target": target,
        "catalogs": catalogs,
        "status": _meta(doc, "crosswalk-status"),
        "source_catalog_stored": stored.get(source) is not None if source else None,
        "target_catalog_stored": stored.get(target) is not None if target else None,
        "catalogs_stored": {c: stored[c] is not None for c in catalogs},
        "mappings": [
            {
                "source_catalog": x.source_catalog,
                "source_control": x.source,
                "target_catalog": x.target_catalog,
                "target_control": x.target,
                "relationship": x.relationship,
                "status": x.status,
                "why": x.why,
                "source_stored": is_stored(x.source_catalog, x.source),
                "target_stored": is_stored(x.target_catalog, x.target),
            }
            for x in links
        ],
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
