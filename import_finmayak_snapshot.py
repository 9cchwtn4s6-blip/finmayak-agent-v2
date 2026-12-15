"""Import saved, signed-out FinMayak pages into the private offline frontend."""

import argparse
import gzip
import hashlib
import json
import re
import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parent
DESTINATION = ROOT / "static" / "finmayak"
BOOT = re.compile(r'<script\b[^>]*\bdata-page="app"[^>]*>(.*?)</script>', re.S)
ASSET = re.compile(r'(?:href|src)="(/assets/[\w.-]+\.(?:css|js))"')
COMPONENTS = {
    "main", "funds/index", "funds/show", "funds/compare", "groups/index", "leaders/index",
    "groups/show", "groups/category", "groups/segment", "leaders/show", "learn/index", "learn/show",
    "market/index", "methodology", "methodology/rating", "disclosure", "docs/cookie",
    "onboarding/guide", "onboarding/story", "onboarding/hub", "onboarding/cards",
    "companies/index", "companies/show", "error",
}


def load_capture(path):
    source = path.read_text(encoding="utf-8")
    match = BOOT.search(source)
    if not match:
        return None
    page = json.loads(match[1])
    url = urlsplit(page["url"])
    if url.netloc or not url.path.startswith("/") or page["component"] not in COMPONENTS:
        return None
    page = {key: value for key, value in page.items() if key not in {"ssrHead", "ssrBody"}}
    page["props"]["auth"] = {"user": None, "is_author": False, "posts_public": False}
    return url, page, set(ASSET.findall(source))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    routes = {}
    catalog_pages = {}
    ordered_pages = defaultdict(dict)
    compare_examples = {}
    market_views = {}
    market_stories = {}
    error_page = None
    required_assets = set()
    for path in sorted(args.captures.glob("*.html")):
        if path.stem.endswith("-rendered"):
            continue
        capture = load_capture(path)
        if capture is None:
            continue
        url, page, assets = capture
        required_assets.update(assets)
        if page["component"] == "error":
            error_page = page
            continue
        if url.path == "/funds":
            query = parse_qs(url.query)
            catalog = page["props"]["funds"]
            if path.stem.startswith("funds-sort--"):
                props = page["props"]
                ordered_pages[props["sort"] + ":" + props["direction"]][catalog["current_page"]] = catalog
            if query.keys() - {"page"}:
                continue
            catalog_pages[catalog["current_page"]] = catalog
            if catalog["current_page"] != 1:
                continue
        if url.path == "/compare" and url.query:
            compare_examples.update({str(fund["id"]): fund for fund in page["props"]["funds"]})
            continue
        if url.path == "/market" and url.query:
            props = page["props"]
            scope = ",".join(sorted(props["scopes"]))
            if props.get("story"):
                market_stories[props["story"] + ":" + scope] = props
            else:
                market_views[props["view"] + ":" + scope] = props
            continue
        if url.path == "/onboarding/guide" and url.query:
            continue
        routes[url.path] = page

    catalog = catalog_pages[1]
    if set(catalog_pages) != set(range(1, catalog["last_page"] + 1)):
        raise SystemExit("The published catalog capture is missing pages.")
    rows = [row for page in catalog_pages.values() for row in page["data"]]
    if len({str(row["id"]) for row in rows}) != catalog["total"] or len(rows) != catalog["total"]:
        raise SystemExit("The catalog total, row count and unique ID count disagree.")
    rows = [row for n in sorted(catalog_pages) for row in catalog_pages[n]["data"]]
    ids = {row["id"] for row in rows}
    catalog_orders = {}
    for key, pages in ordered_pages.items():
        ordered_ids = [row["id"] for n in sorted(pages) for row in pages[n]["data"]]
        if len(ordered_ids) == len(ids) and set(ordered_ids) == ids:
            catalog_orders[key] = ordered_ids

    assets = args.captures / "assets"
    missing = sorted(asset for asset in required_assets if not (assets / Path(asset).name).is_file())
    if missing:
        raise SystemExit("Missing public frontend assets: " + ", ".join(missing))
    for suffix in (".js", ".css"):
        entries = [asset for asset in required_assets if asset.endswith(suffix) and Path(asset).name.startswith("app-")]
        if len(entries) != 1:
            raise SystemExit("The captures contain conflicting frontend versions.")
    code = next(asset for asset in required_assets if asset.endswith(".js") and Path(asset).name.startswith("app-"))
    css = next(asset for asset in required_assets if asset.endswith(".css") and Path(asset).name.startswith("app-"))
    target_assets = DESTINATION / "assets"
    target_assets.mkdir(parents=True, exist_ok=True)
    for item in assets.iterdir():
        if item.is_file() and item.suffix in {".js", ".css", ".woff", ".woff2", ".svg", ".png", ".webp"}:
            shutil.copyfile(item, target_assets / item.name)
    docs = DESTINATION / "docs"
    docs.mkdir(exist_ok=True)
    for item in args.captures.glob("docs--*.pdf"):
        if item.read_bytes().startswith(b"%PDF-"):
            shutil.copyfile(item, docs / item.name.removeprefix("docs--"))

    payload = {
        "date": args.date.isoformat(),
        "routes": routes,
        "rows": rows,
        "compare_examples": compare_examples,
        "catalog_orders": catalog_orders,
        "market_views": market_views,
        "market_stories": market_stories,
        "error_page": error_page,
        "entry": code,
        "css": css,
    }
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    compressed = gzip.compress(data, mtime=0)
    (DESTINATION / "snapshot.json.gz").write_bytes(compressed)
    manifest = ROOT / "docs" / "replica" / "snapshot-manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({
        "snapshot_date": args.date.isoformat(),
        "source": "https://finmayak.com",
        "page_bundle_version": routes["/"]["version"],
        "rating_as_of": routes["/funds"]["props"]["ratingAsOf"],
        "catalog_pages": len(catalog_pages),
        "catalog_funds": len(rows),
        "catalog_orderings": sorted(catalog_orders),
        "public_pages": len(routes),
        "fund_card_pages": sum(route.startswith("/funds/") for route in routes),
        "funds_with_native_comparison": len(compare_examples),
        "market_scope_views": len(market_views),
        "market_stories": len(market_stories),
        "snapshot": "static/finmayak/snapshot.json.gz",
        "snapshot_sha256": hashlib.sha256(compressed).hexdigest(),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cards = sum(route.startswith("/funds/") for route in routes)
    print(f"Imported {len(routes)} routes ({cards} fund cards), {len(rows)} catalog entries and {len(list(target_assets.iterdir()))} assets.")


if __name__ == "__main__":
    main()
