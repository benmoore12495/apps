"""OPTIONAL paid connectors for property-level home data. Run only when keys are present.

RENTCAST_API_KEY  -> active for-sale listings per target ZIP (address, list price, days on market,
                     price history) = the 'is this house for sale and at what price' unit table.
ATTOM_API_KEY     -> pre-foreclosure / auction / REO events + recorded mortgage details by ZIP.
                     In Georgia (non-judicial) the first public default signal is the Notice of Sale
                     Under Power, published ~4 weeks before the first-Tuesday courthouse auction.
Endpoints per vendor docs; verify paths/fields on your plan before relying on them.
"""
import os

import pandas as pd

from ..common import CFG, http_get, log, save


def rentcast():
    key = os.environ.get("RENTCAST_API_KEY")
    if not key:
        log.info("RENTCAST_API_KEY not set; skipping listings")
        return
    rows = []
    for z in sorted(CFG["zip_set"]):
        offset = 0
        while True:
            r = http_get("https://api.rentcast.io/v1/listings/sale", headers={"X-Api-Key": key},
                         params={"zipCode": z, "status": "Active", "limit": 500, "offset": offset}).json()
            rows += r
            if len(r) < 500:
                break
            offset += 500
    save(pd.DataFrame(rows), "listings_for_sale")


def attom():
    key = os.environ.get("ATTOM_API_KEY")
    if not key:
        log.info("ATTOM_API_KEY not set; skipping foreclosure events")
        return
    rows = []
    for z in sorted(CFG["zip_set"]):
        page = 1
        while True:
            j = http_get("https://api.gateway.attomdata.com/propertyapi/v1.0.0/saleshistory/snapshot",
                         headers={"apikey": key, "accept": "application/json"},
                         params={"postalcode": z, "page": page, "pagesize": 100}).json()
            props = j.get("property", [])
            rows += props
            if len(props) < 100:
                break
            page += 1
    save(pd.json_normalize(rows), "attom_property_events")


def run():
    rentcast()
    attom()
