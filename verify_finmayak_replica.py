"""Verify the offline public routes against saved FinMayak browser responses."""

import argparse
import hashlib
import io
import json
import mimetypes
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from finmayak_snapshot import SNAPSHOT, snapshot, snapshot_page
from import_finmayak_snapshot import load_capture


ORIGINAL = "https://finmayak.com"
LOCAL = "http://127.0.0.1:8000"
VIEWPORTS = ((1920, 1080), (1440, 900), (1280, 900), (390, 844))
HIDE_ADDITIONS = """
.contest-launch, .contest-inline, [data-contest-slot] { display: none !important; }
"""


class PublicLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()
        self.title = ""
        self._reading_title = False

    def handle_starttag(self, tag, attributes):
        if tag == "title":
            self._reading_title = True
        href = dict(attributes).get("href") if tag == "a" else None
        if href:
            url = urlsplit(href)
            if url.netloc in ("", "finmayak.com") and url.path.startswith("/"):
                self.paths.add(url.path)

    def handle_endtag(self, tag):
        if tag == "title":
            self._reading_title = False

    def handle_data(self, data):
        if self._reading_title:
            self.title += data


def load_sources(directories):
    sources = {}
    for directory in directories:
        for path in sorted(directory.glob("*.html")):
            if path.stem.endswith("-rendered"):
                continue
            captured = load_capture(path)
            if captured is not None:
                url, page, assets = captured
                key = url.path + (f"?{url.query}" if url.query else "")
                sources[key] = (path, page, sorted(assets))
    return sources


def store_manifest(path, data, sources):
    routes = []
    missing_links = defaultdict(set)
    for route, local_page in sorted(data["routes"].items()):
        saved = sources.get(route)
        if saved is None:
            routes.append({"url": ORIGINAL + route, "local": route, "template": local_page["component"],
                           "capture": None})
            continue
        capture, page, assets = saved
        links = PublicLinks()
        links.feed(capture.read_text(encoding="utf-8"))
        for href in links.paths:
            if href not in data["routes"] and not (href.startswith("/docs/") and
                   (SNAPSHOT / "docs" / Path(href).name).is_file()):
                missing_links[href].add(route)
        props = page["props"]
        title = props.get("seoTitle") or next(
            (item.get("title") or item.get("name") for key in ("article", "company", "group")
             if isinstance(item := props.get(key), dict) and (item.get("title") or item.get("name"))), None
        )
        routes.append({
            "url": ORIGINAL + route, "local": route, "template": page["component"],
            "capture": capture.name, "status": 200, "version": page["version"],
            "title": title or links.title.strip() or None, "assets": assets,
            "saved_at": datetime.fromtimestamp(capture.stat().st_mtime, timezone.utc).isoformat(),
        })
    path.write_text(json.dumps({
        "snapshot_date": data["date"], "routes": routes,
        "missing_links": {key: sorted(value) for key, value in sorted(missing_links.items())},
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def compare_route_contracts(data, sources):
    from starlette.requests import Request

    results = []
    for path in sorted(data["routes"]):
        if path not in sources:
            results.append({"path": path, "error": "Source response is missing"})
            continue
        _, public, assets = sources[path]
        request = Request({
            "type": "http", "method": "GET", "scheme": "http", "path": path,
            "query_string": b"", "headers": [(b"x-inertia", b"true")], "server": ("127.0.0.1", 8000),
        })
        response = snapshot_page(request)
        local = json.loads(response.body)
        expected = dict(public["props"])
        rendered = dict(local["props"])
        if path == "/funds":
            # The browser preserves query parameters in paginator hrefs. Check the actual rows
            # and pagination numbers independently of parameter order and URL encoding.
            for props in (expected, rendered):
                props["funds"] = {key: value for key, value in props["funds"].items()
                                  if key in {"current_page", "data", "from", "to", "last_page", "per_page", "total"}}
        differences = sorted(key for key in expected.keys() | rendered.keys() if expected.get(key) != rendered.get(key))
        missing_assets = [asset for asset in assets if not (SNAPSHOT / "assets" / Path(asset).name).is_file()]
        results.append({
            "path": path, "status": response.status_code,
            "component_matches": local["component"] == public["component"],
            "prop_differences": differences, "missing_assets": missing_assets,
        })
    return results


def compare_images(original, local):
    from PIL import Image, ImageChops

    first = Image.open(io.BytesIO(original)).convert("RGB")
    second = Image.open(io.BytesIO(local)).convert("RGB")
    if first.size != second.size:
        raise ValueError(f"{first.size} and {second.size} differ")
    diff = ImageChops.difference(first, second)
    if diff.getbbox() is None:
        return 1.0, diff
    red, green, blue = diff.split()
    equal = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram()[0]
    return equal / (first.width * first.height), diff


@contextmanager
def serve_fixtures():
    class FixtureRequest(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            kind = "text/html; charset=utf-8"
            status = self.server.source_status
            headers = {"Cache-Control": "no-store"}
            if path.startswith("/assets/"):
                asset = SNAPSHOT / "assets" / Path(path).name
                if path != f"/assets/{asset.name}" or not asset.is_file():
                    self.send_error(404)
                    return
                content = asset.read_bytes()
                kind = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                if asset.suffix == ".js":
                    kind = "application/javascript"
                status = 200
                headers = {"Cache-Control": "public, max-age=3600, immutable"}
            elif path == self.server.source_route:
                content = self.server.source_content
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; object-src 'none'"
                )
            else:
                self.send_error(404)
                return
            self.send_response(status)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Content-Type", kind)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            try:
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), FixtureRequest) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server, f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


def compare_pages(args, sources, output, cases):
    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as playwright, serve_fixtures() as (fixture, fixture_base):
        browser = playwright.chromium.launch(channel=args.channel, headless=True)
        for width, height in (VIEWPORTS[:1] if args.all_routes else VIEWPORTS):
            context = browser.new_context(viewport={"width": width, "height": height},
                                          locale="ru-RU", reduced_motion="reduce")
            original = context.new_page()
            local = context.new_page()
            source = None
            expected_status = 200

            def serve_original(route):
                url = urlsplit(route.request.url)
                if url.netloc != "finmayak.com":
                    return route.abort()
                if route.request.resource_type == "document":
                    return route.fulfill(path=source, status=expected_status, content_type="text/html; charset=utf-8")
                if url.path.startswith("/assets/"):
                    asset = SNAPSHOT / "assets" / Path(url.path).name
                    if asset.is_file():
                        return route.fulfill(path=asset)
                return route.abort()

            if not args.fixture_http:
                original.route("**/*", serve_original)
            for case in cases:
                if width not in case.get("widths", [width]):
                    continue
                route = case["route"]
                result = dict(case, width=width, height=height)
                try:
                    source = sources[case.get("reference", route)][0]
                    expected_status = case.get("status", 200)
                    fixture.source_route = urlsplit(route).path
                    fixture.source_content = source.read_bytes()
                    fixture.source_status = expected_status
                    originals = []
                    for page, base in ((original, fixture_base if args.fixture_http else ORIGINAL), (local, args.base)):
                        try:
                            response = page.goto(base + route, wait_until="commit", timeout=22000)
                        except Exception as error:
                            raise RuntimeError(f"{'Original' if page == original else 'Local'} navigation: {error}") from error
                        if response.status != expected_status:
                            raise ValueError(f"{base} returned HTTP {response.status}")
                        page.locator(case.get("ready", "main")).first.wait_for(timeout=15000)
                        if base == args.base:
                            page.add_style_tag(content=HIDE_ADDITIONS)
                        if expected_status == 200:
                            page.locator('[aria-label="Уведомление об использовании cookie"]').wait_for(timeout=15000)
                        page.evaluate("""async () => {
                            await document.fonts.load('400 14px Manrope', 'ФинМаяк');
                            await document.fonts.ready;
                        }""")
                        if selector := case.get("click"):
                            page.locator(selector).first.click(timeout=6500)
                        if selector := case.get("wait"):
                            page.locator(selector).first.wait_for(timeout=6500)
                        if selector := case.get("scroll"):
                            page.locator(selector).first.wait_for(timeout=6500)
                            page.locator(selector).first.evaluate("""async node => {
                                for (const timing of document.getAnimations()) {
                                    if (Number.isFinite(timing.effect?.getComputedTiming().endTime)) timing.finish();
                                }
                                await new Promise(resolve => setTimeout(resolve, 750));
                                const target = node.getBoundingClientRect().top + scrollY;
                                window.scrollTo({top: target, behavior: "instant"});
                            }""")
                        await_scroll = case.get("scroll") or case.get("click")
                        if await_scroll:
                            page.evaluate("""() => new Promise(resolve => {
                                let prev = null, stable = 0;
                                const frame = () => {
                                    const next = [scrollX, scrollY].join(",");
                                    stable = next === prev ? stable + 1 : 0;
                                    prev = next;
                                    if (stable >= 16) resolve();
                                    else requestAnimationFrame(frame);
                                };
                                requestAnimationFrame(frame);
                            })""")
                        if selector := case.get("crop"):
                            originals.append(page.locator(selector).first.screenshot(animations="disabled"))
                        else:
                            originals.append(page.screenshot(animations="disabled"))
                    fraction, diff = compare_images(*originals)
                    result["identical_rgb_pct"] = round(fraction * 100, 4)
                    result["pixel_identical"] = fraction == 1
                    if args.save_images or fraction != 1:
                        key = f"{width}-{hashlib.sha256(json.dumps(case, sort_keys=True).encode()).hexdigest()[:10]}"
                        (output / f"{key}-original.png").write_bytes(originals[0])
                        (output / f"{key}-local.png").write_bytes(originals[1])
                        diff.save(output / f"{key}-diff.png")
                        result["images"] = key
                except Exception as error:
                    result["error"] = str(error).splitlines()[0]
                results.append(result)
                with (output / "browser-progress.jsonl").open("a", encoding="utf-8") as progress:
                    progress.write(json.dumps(result, ensure_ascii=False) + "\n")
                print(width, route, result.get("identical_rgb_pct", result.get("error")), flush=True)
            context.close()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=Path("reference/qa"))
    parser.add_argument("--manifest", type=Path, default=Path("docs/replica/route-manifest.json"))
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--base", default=LOCAL)
    parser.add_argument("--all-routes", action="store_true")
    parser.add_argument("--shard", type=int, default=1)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--skip-manifest", action="store_true")
    parser.add_argument("--fixture-http", action="store_true")
    parser.add_argument("--contracts", action="store_true")
    parser.add_argument("--save-images", action="store_true")
    args = parser.parse_args()
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    data = snapshot()
    sources = load_sources(args.captures)
    if not args.skip_manifest:
        store_manifest(args.manifest, data, sources)
    if args.contracts:
        contracts = compare_route_contracts(data, sources)
        (args.out / "route-contracts.json").write_text(json.dumps(contracts, ensure_ascii=False, indent=2),
                                                      encoding="utf-8")
        mismatches = [entry for entry in contracts if entry.get("status") != 200 or
                      not entry.get("component_matches") or entry.get("prop_differences") or entry.get("missing_assets")]
        print(f"{len(contracts) - len(mismatches)}/{len(contracts)} public route contracts match")
        for mismatch in mismatches:
            print(mismatch)
        if mismatches:
            raise SystemExit(1)
    if args.cases:
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
    elif args.all_routes:
        cases = [{"route": route} for route in sorted(data["routes"])]
    else:
        return
    if not 1 <= args.shard <= args.shards:
        parser.error("--shard must be between 1 and --shards")
    cases = cases[args.shard - 1::args.shards]
    (args.out / "browser-progress.jsonl").write_text("", encoding="utf-8")
    results = compare_pages(args, sources, args.out, cases)
    (args.out / "browser-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    if any(not result.get("pixel_identical") for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
