"""Download public FinMayak pages and resources for a new offline snapshot."""

import argparse
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from itertools import combinations
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from import_finmayak_snapshot import load_capture
from verify_finmayak_replica import PublicLinks


ORIGIN = "https://finmayak.com"
SECTIONS = {"/", "/onboarding", "/onboarding/guide", "/onboarding/story", "/onboarding/cards",
            "/funds", "/groups", "/leaders", "/market", "/compare", "/learn", "/methodology",
            "/disclosure", "/companies"}
PUBLIC_BRANCH = re.compile(r"^/(?:funds|groups|leaders|learn|methodology|companies)/[a-z0-9_-]+$")
ASSET_NAME = re.compile(r"[\w.-]+\.(?:js|css|woff2?|svg|png|webp)")
RELATIVE_ASSET = re.compile(r'(?:"|\x27|`)(?:\./|/assets/)([\w.-]+\.(?:js|css|woff2?|svg|png|webp))')
STATIC_IMPORT = re.compile(r'\bfrom["\x27]\./([\w.-]+\.js)')
ERROR_ROUTE = "/finmayak-demo-route-not-found"


def fetch(path, destination, status=200):
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError(f"Unexpected public path {path}")
    request = Request(ORIGIN + path, headers={"User-Agent": "FinMayak local contest snapshot"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=20) as response:
                if urlsplit(response.url).netloc != "finmayak.com" or response.status != status:
                    raise ValueError(f"Unexpected response for {path}")
                content = response.read()
                break
        except HTTPError as error:
            if status == error.code == 404:
                content = error.read()
                break
            if error.code < 500 or attempt == 2:
                raise
        except (URLError, TimeoutError, ConnectionError, IncompleteRead):
            if attempt == 2:
                raise
    destination.parent.mkdir(exist_ok=True, parents=True)
    destination.write_bytes(content)
    return destination


def page_name(path):
    return (path.strip("/").replace("/", "--") or "home") + ".html"


def collect_pages(root, pool):
    sitemap = fetch("/sitemap.xml", root / "sitemap.xml")
    urls = {
        urlsplit(element.text).path for element in ET.parse(sitemap).iter()
        if element.tag.rsplit("}", 1)[-1] == "loc" and urlsplit(element.text).netloc == "finmayak.com"
    }
    remaining = SECTIONS | {url for url in urls if PUBLIC_BRANCH.fullmatch(url)}
    done = set()
    documents = set()
    assets = set()
    while remaining:
        batch = sorted(remaining - done)
        remaining.clear()
        for path, saved in zip(batch, pool.map(lambda url: fetch(url, root / page_name(url)), batch)):
            captured = load_capture(saved)
            if captured is None:
                raise ValueError(f"No public page data for {path}")
            done.add(path)
            assets.update(captured[2])
            links = PublicLinks()
            links.feed(saved.read_text(encoding="utf-8"))
            remaining.update(link for link in links.paths if PUBLIC_BRANCH.fullmatch(link) and link not in done)
            documents.update(link for link in links.paths if re.fullmatch(r"/docs/[\w-]+\.pdf", link))
        remaining.difference_update(done)
    documents.add("/docs/pravila-cookie.pdf")
    for path in pool.map(lambda url: fetch(url, root / url.strip("/").replace("/", "--")), sorted(documents)):
        if not path.read_bytes().startswith(b"%PDF-"):
            raise ValueError(f"Invalid PDF capture: {path.name}")
    return assets


def collect_variants(root, pool, assets):
    base = load_capture(root / "funds.html")[1]["props"]["funds"]
    catalog = [fetch(f"/funds?page={page}", root / f"funds-p{page}.html") for page in range(2, base["last_page"] + 1)]
    ids = [str(fund["id"]) for fund in base["data"]]
    for item in catalog:
        ids.extend(str(fund["id"]) for fund in load_capture(item)[1]["props"]["funds"]["data"])
    ids.extend(path.stem.removeprefix("funds--") for path in root.glob("funds--*.html") if
               path.stem.removeprefix("funds--") not in ids)

    variants = []
    for index in range(0, len(ids), 5):
        query = urlencode({"funds": ",".join(ids[index:index + 5])})
        variants.append(("/compare?" + query, f"compare--batch-{index // 5:02}.html"))
    for scope_count in range(1, 4):
        for scopes in combinations(("main", "young", "unrated"), scope_count):
            for view in ("stats", "stories"):
                query = urlencode({"scope": ",".join(scopes), "view": view})
                variants.append(("/market?" + query, "market--" + view + "--" + "-".join(scopes) + ".html"))
    for story in ("growth", "fees"):
        variants.append(("/market?" + urlencode({"view": "stories", "story": story}), f"market-story-{story}.html"))
    for sort in ("actual_ter_pct", "nav", "return_2y", "full_name"):
        for direction in ("asc", "desc"):
            for page in range(1, base["last_page"] + 1):
                query = urlencode({"sort": sort, "direction": direction, "page": page})
                variants.append(("/funds?" + query, f"funds-sort--{sort}--{direction}--{page}.html"))
    for item in pool.map(lambda variant: fetch(variant[0], root / variant[1]), variants):
        captured = load_capture(item)
        if captured is None:
            raise ValueError(f"No public page data in {item.name}")
        assets.update(captured[2])
    error = fetch(ERROR_ROUTE, root / "finmayak-demo-route-not-found.html", status=404)
    assets.update(load_capture(error)[2])


def collect_assets(root, pool, urls):
    names = {path.rsplit("/", 1)[1] for path in urls}
    downloaded = set()
    while names - downloaded:
        batch = sorted(name for name in names - downloaded if ASSET_NAME.fullmatch(name))
        for file in pool.map(lambda name: fetch("/assets/" + name, root / "assets" / name), batch):
            if file.suffix in {".js", ".css"}:
                source = file.read_text(encoding="utf-8")
                if file.name.startswith("app-") and file.suffix == ".js":
                    names.update(STATIC_IMPORT.findall(source))
                elif file.suffix == ".css":
                    names.update(re.findall(r"url\([\x22\x27]?/assets/([\w.-]+)", source))
                else:
                    names.update(RELATIVE_ASSET.findall(source))
        downloaded.update(batch)
        names = {name for name in names if ASSET_NAME.fullmatch(name)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assets = collect_pages(args.destination, pool)
        collect_variants(args.destination, pool, assets)
        collect_assets(args.destination, pool, assets)
    print(f"Captured {len(list(args.destination.glob('*.html')))} public responses in {args.destination}")


if __name__ == "__main__":
    main()
