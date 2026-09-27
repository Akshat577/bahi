import hashlib
import secrets
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business, Membership, TallySyncKey
from ..security import get_business
from ..services import tally
from ..services.permissions import READ, WRITE, require
from ..services.ratelimit import RateLimit

router = APIRouter(prefix="/tally", tags=["tally"])
SYNC_EXPORTS = RateLimit(120, 60 * 60, "Tally sync requests")  # per key


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _xml_response(xml: str, filename: str) -> Response:
    return Response(
        xml.encode("utf-8"),
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _export(
    db: Session,
    business: Business,
    part: str,
    date_from: date | None,
    date_to: date | None,
    company: str | None,
    openings: bool,
    billwise: bool,
) -> tuple[str, str]:
    ex = tally.TallyExport(db, business)
    stamp = f"{date_from or 'start'}_to_{date_to or date.today()}"
    if part == "masters":
        return ex.masters_xml(date_from, openings, billwise, company), f"Bahi_masters_{stamp}.xml"
    xml, _ = ex.vouchers_xml(date_from, date_to, billwise, company)
    return xml, f"Bahi_transactions_{stamp}.xml"


# --- files for TallyPrime's Import screen ---


@router.get("/export")
def export(
    part: Literal["masters", "vouchers"],
    date_from: date | None = None,
    date_to: date | None = None,
    company: str | None = None,
    openings: bool = True,
    billwise: bool = True,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    require(business, "reports", READ)
    xml, name = _export(db, business, part, date_from, date_to, company, openings, billwise)
    return _xml_response(xml, name)


@router.get("/summary")
def summary(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    """What an export of this period contains, before downloading it."""
    require(business, "reports", READ)
    ex = tally.TallyExport(db, business)
    counts: dict[str, int] = {}
    for v in ex.books.vouchers(date_from, date_to):
        if v.kind != "Opening":
            t = ex.voucher_type(v)
            counts[t] = counts.get(t, 0) + 1
    return {"vouchers": counts, "total": sum(counts.values()), "ledgers": len(ex.ledgers)}


# --- ledger names and groups as they should appear in Tally ---


@router.get("/ledgers")
def ledgers(date_from: date | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "reports", READ)
    return {"groups": tally.TALLY_GROUPS, "ledgers": tally.ledger_list(db, business, date_from)}


class MappingIn(BaseModel):
    kind: Literal["account", "party", "walkin", "retained"]
    ref_id: int = 0
    tally_name: str | None = Field(default=None, max_length=200)
    tally_group: str | None = None


@router.put("/ledgers")
def save_ledgers(items: list[MappingIn], business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "accounting", WRITE)
    for m in items:
        tally.save_mapping(db, business, m.kind, m.ref_id, m.tally_name, m.tally_group)
    db.commit()
    return {"ledgers": tally.ledger_list(db, business, None)}


# --- sync keys for the connector that pushes straight into TallyPrime ---


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class KeyIn(BaseModel):
    label: str = Field(min_length=1, max_length=100)


@router.get("/keys")
def list_keys(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "accounting", WRITE)
    rows = db.scalars(
        select(TallySyncKey)
        .where(TallySyncKey.business_id == business.id, TallySyncKey.revoked_at.is_(None))
        .order_by(TallySyncKey.id.desc())
    )
    return [
        {
            "id": k.id,
            "label": k.label,
            "prefix": k.prefix,
            "created_by": k.created_by,
            "created_at": k.created_at.isoformat() + "Z",
            "last_used_at": k.last_used_at.isoformat() + "Z" if k.last_used_at else None,
        }
        for k in rows
    ]


@router.post("/keys", status_code=201)
def create_key(data: KeyIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """A key is shown once. It can only read this business's Tally export, nothing else."""
    require(business, "accounting", WRITE)
    key = "bahi_tk_" + secrets.token_urlsafe(32)
    db.add(
        TallySyncKey(
            business_id=business.id,
            label=data.label.strip(),
            key_hash=_hash(key),
            prefix=key[:14],
            created_by=business.actor.name,
        )
    )
    db.commit()
    return {"key": key}


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(key_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "accounting", WRITE)
    k = db.get(TallySyncKey, key_id)
    if k is None or k.business_id != business.id:
        raise HTTPException(404, "Key not found")
    k.revoked_at = _now()
    db.commit()
    return Response(status_code=204)


def _key_business(key: str | None, db: Session) -> Business:
    if not key:
        raise HTTPException(401, "Missing X-Tally-Key")
    k = db.scalar(select(TallySyncKey).where(TallySyncKey.key_hash == _hash(key), TallySyncKey.revoked_at.is_(None)))
    if k is None:
        raise HTTPException(401, "This Tally sync key is invalid or was revoked")
    SYNC_EXPORTS.hit(f"key:{k.id}")
    k.last_used_at = _now()
    db.commit()
    business = db.get(Business, k.business_id)
    # The key can only reach this read-only export, so it runs with the owner's view of this one business.
    business.role = "owner"
    business.actor = db.scalar(
        select(Membership).where(Membership.business_id == business.id, Membership.role == "owner")
    ).user
    return business


@router.get("/sync/export")
def sync_export(
    part: Literal["masters", "vouchers"],
    date_from: date | None = None,
    date_to: date | None = None,
    company: str | None = None,
    openings: bool = True,
    billwise: bool = True,
    x_tally_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """What the connector script fetches. Authenticated by a sync key instead of a login."""
    business = _key_business(x_tally_key, db)
    xml, name = _export(db, business, part, date_from, date_to, company, openings, billwise)
    return _xml_response(xml, name)


@router.get("/connector.ps1")
def connector(request: Request):
    """The PowerShell connector (Windows has PowerShell built in). The Bahi address is filled in."""
    base = str(request.base_url).rstrip("/")
    script = CONNECTOR.replace("__BAHI_URL__", base)
    return Response(
        script.encode("utf-8-sig"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bahi-tally-sync.ps1"'},
    )


CONNECTOR = r"""<#
Bahi -> TallyPrime sync. Pushes a period's ledgers and vouchers from Bahi into the company open in TallyPrime.

One-time setup in TallyPrime: F1 (Help) > Settings > Connectivity > Client/Server configuration:
  TallyPrime acts as = Both (or Server), Port = 9000. Then open the company you want to sync into.

Run in PowerShell on the PC where TallyPrime is open:
  powershell -ExecutionPolicy Bypass -File bahi-tally-sync.ps1 -Key bahi_tk_... -From 2025-04-01 -To 2026-03-31

Re-running for the same period updates the vouchers already sent (they carry a stable ID) instead of
duplicating them. Ledgers that already exist in Tally are left as they are.
Use -NoOpenings when the Tally company already has its own opening balances.
#>
param(
    [Parameter(Mandatory = $true)][string]$Key,
    [string]$From = "",
    [string]$To = "",
    [string]$Company = "",
    [string]$TallyUrl = "http://localhost:9000",
    [string]$BahiUrl = "__BAHI_URL__",
    [switch]$NoOpenings
)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Fetch($part) {
    $q = "part=$part&date_from=$From&date_to=$To&company=$([uri]::EscapeDataString($Company))"
    if ($NoOpenings) { $q += "&openings=false" }
    $r = Invoke-WebRequest -Uri "$BahiUrl/api/tally/sync/export?$q" -Headers @{ "X-Tally-Key" = $Key } -UseBasicParsing
    return [System.Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
}

function Push($label, $xml) {
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($xml)
        $r = Invoke-WebRequest -Uri $TallyUrl -Method Post -Body $bytes -ContentType "text/xml; charset=utf-8" -UseBasicParsing
    } catch {
        Write-Host "Could not reach TallyPrime at $TallyUrl. Is it open, with a company loaded and port 9000 enabled?" -ForegroundColor Red
        exit 1
    }
    $text = $r.Content
    $n = @{}
    foreach ($tag in "CREATED", "ALTERED", "IGNORED", "ERRORS") {
        $m = [regex]::Matches($text, "<$tag>(\d+)</$tag>")
        $n[$tag] = ($m | ForEach-Object { [int]$_.Groups[1].Value } | Measure-Object -Sum).Sum
    }
    $errors = [regex]::Matches($text, "<LINEERROR>(.*?)</LINEERROR>") | ForEach-Object { $_.Groups[1].Value }
    $exists = @($errors | Where-Object { $_ -match "already exists" })
    $real = @($errors | Where-Object { $_ -notmatch "already exists" })
    Write-Host ("{0}: {1} created, {2} updated, {3} already in Tally" -f $label, $n.CREATED, $n.ALTERED, $exists.Count) -ForegroundColor Green
    foreach ($e in $real) { Write-Host "  Error: $e" -ForegroundColor Yellow }
    return $real.Count
}

Write-Host "Bahi -> TallyPrime ($TallyUrl)"
$bad = Push "Ledgers" (Fetch "masters")
$bad += Push "Vouchers" (Fetch "vouchers")
if ($bad -gt 0) { Write-Host "$bad item(s) need attention (see above)." -ForegroundColor Yellow; exit 2 }
Write-Host "Done." -ForegroundColor Green
"""
