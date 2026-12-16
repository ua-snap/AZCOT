"""Write communities_ak.csv: the Alaska places of the SNAP API place list that lie inside the AZCOT grid.

The place list is the snapshot of https://earthmaps.io/places/communities that NG-IDF used (2026-11-17), read in place
(read only). Kept: region == "Alaska" and latitude >= 59.875 (the southern edge of the AZCOT grid's first row of 0.25
degree cells, centred on 60.0 N). Row order is the snapshot's order; the row number is the coverage's `location` index.

Usage: python make_communities.py [--snapshot PATH]
"""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SNAPSHOT = Path("/import/beegfs/SNAP/jdpaul3/ng-idf_curation_data/raw/earthmaps_places/communities_20261117.json")
LAT_EDGE = 59.875


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=str(SNAPSHOT))
    a = ap.parse_args()
    raw = Path(a.snapshot).read_bytes()
    places = pd.DataFrame(json.loads(raw))
    ak = places[places.region == "Alaska"]
    keep = ak[ak.latitude >= LAT_EDGE].reset_index(drop=True)
    keep.insert(0, "location", range(len(keep)))
    out = keep[["location", "id", "name", "alt_name", "latitude", "longitude"]]
    out.to_csv(HERE / "communities_ak.csv", index=False)
    (HERE / "communities_ak.source.json").write_text(json.dumps({
        "snapshot": str(a.snapshot), "sha256": hashlib.sha256(raw).hexdigest(),
        "source_url": "https://earthmaps.io/places/communities", "snapshot_date": "2026-11-17",
        "rule": f"region == Alaska and latitude >= {LAT_EDGE}",
        "alaska_places": int(len(ak)), "kept": int(len(keep)),
        "dropped_south_of_grid": int(len(ak) - len(keep))}, indent=1) + "\n")
    print(f"{len(keep)} of {len(ak)} Alaska places kept -> communities_ak.csv")


if __name__ == "__main__":
    main()
