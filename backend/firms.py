"""NASA FIRMS Area API client. Not enabled in production."""
import csv
import io
import json
import math
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import quote

SOURCES = ("VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT", "VIIRS_SNPP_NRT")
BBOX = (-6, 30, 37, 48)
MAX_BYTES = 16 * 1024 * 1024
REQUIRED = {"latitude", "longitude", "acq_date", "acq_time", "frp", "confidence"}

def parse_csv(raw, source, now):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if not REQUIRED.issubset(reader.fieldnames or []):
        raise ValueError("Unexpected FIRMS CSV schema")
    features = []
    for row in reader:
        lat, lon, frp = (float(row[k]) for k in ("latitude", "longitude", "frp"))
        if not all(map(math.isfinite, (lat, lon, frp))) or frp < 0:
            raise ValueError("Invalid FIRMS numeric data")
        if not (BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]):
            raise ValueError("Detection outside requested domain")
        observed = datetime.strptime(row["acq_date"] + row["acq_time"].zfill(4), "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
        if observed > now + timedelta(minutes=5):
            raise ValueError("Unexpected future acquisition")
        if observed < now - timedelta(hours=24):
            continue
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                         "properties": {"observed_at": observed.isoformat(), "frp_mw": frp,
                                        "confidence": row["confidence"], "source": source,
                                        "satellite": row.get("satellite"), "daynight": row.get("daynight")}})
    return features

def main():
    key = os.environ.get("FIRMS_MAP_KEY")
    if not key:
        raise SystemExit("FIRMS_MAP_KEY missing")
    now = datetime.now(timezone.utc)
    features = []
    for source in SOURCES:
        url = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/" + quote(key, safe="") + "/" + source + "/" + ",".join(map(str, BBOX)) + "/2"
        try:
            with urlopen(url, timeout=30) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("Response too large")
            features.extend(parse_csv(raw, source, now))
        except Exception as exc:
            raise SystemExit(f"FIRMS acquisition failed for {source}: {type(exc).__name__}") from None
    features.sort(key=lambda f: f["properties"]["observed_at"], reverse=True)
    data = {"type": "FeatureCollection", "features": features,
            "metadata": {"retrieved_at": now.isoformat(), "window_hours": 24, "bbox": BBOX,
                         "sources": SOURCES, "attribution": "NASA FIRMS / LANCE",
                         "disclaimer": "Thermal anomalies, not confirmed wildfires; coverage is incomplete."}}
    path = Path("data/hotspots.geojson")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    print(f"FIRMS detections: {len(features)}")

if __name__ == "__main__":
    main()
