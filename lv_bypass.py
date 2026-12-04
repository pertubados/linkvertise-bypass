# language: Python 3.11, file: lv_bypass.py, target: linkvertise.com / .net / mirrors, requires: pip install requests playwright && playwright install chromium
"""Resolve the destination behind a linkvertise URL without doing its ad/task steps.

Engines:
  1. fast     - plain HTTP: redirect chain, embedded HTML/JSON scrape
  2. graphql  - drive the access flow, complete ad/wait tasks, read DetailPageTargetData
  3. browser  - Playwright fallback: response sniffing, popup + window.open capture

Usage:
  python lv_bypass.py "https://linkvertise.com/1302016/INVkJTGeens"
  python lv_bypass.py -f links.txt --json --out resolved.txt
  python lv_bypass.py URL --brave --headed --no-turbo --timeout 60
  python lv_bypass.py URL --wait --max-wait 7200 --no-browser
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import unquote, urlparse

import requests

LV_HOSTS = (
    "linkvertise.com", "linkvertise.net", "linkvertise.de",
    "lvt.to", "lnk.vip", "linkvertise.co",
)

NOISE_HOSTS = (
    "google.com", "google.ad", "googleusercontent.com", "googleapis.com",
    "gstatic.com", "googlesyndication.com", "googletagmanager.com",
    "doubleclick.net", "adservice.google.com", "amazon-adsystem.com",
    "ads-twitter.com", "facebook.com", "fbcdn.net", "instagram.com",
    "tiktok.com", "cloudflare.com", "jsdelivr.net", "unpkg.com",
    "cdnjs.cloudflare.com", "jquery.com", "w3.org", "schema.org",
    "localhost", "example.com",
)

URL_RE = re.compile(r"https?://[^\s<>\"'`\\]+", re.I)

ASSET_EXT = (
    ".js", ".mjs", ".css", ".map", ".json", ".woff", ".woff2", ".ttf",
    ".eot", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".mp4", ".mp3", ".wasm", ".txt", ".xml", ".pdf",
)

ASSET_HOSTS = (
    "churnkey.co", "chargebee.com", "googletagmanager.com", "google-analytics.com",
    "hotjar.com", "jotform.com", "intercom.io", "stripe.com", "cloudflareinsights.com",
    "adspirit.de", "adspirit.com", "adnxs.com", "adsrvr.org", "criteo.com",
    "taboola.com", "outbrain.com", "pubmatic.com", "rubiconproject.com",
    "imagedelivery.net", "gateway.sentry.io",
)

NON_DESTINATION_PATH = (
    "privacy", "impressum", "terms", "cookie", "legal", "gdpr",
    "optout", "unsubscribe", "imprint", "support", "/faq",
)

BRAVE_PATHS = (
    r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
    "/usr/bin/brave-browser",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
)


def find_brave() -> str:
    for path in BRAVE_PATHS:
        if path and os.path.isfile(path):
            return path
    raise RuntimeError("Brave not found; pass --brave-path /caminho/para/brave.exe")

# Historical / community-reported resolution shapes. Best-effort: linkvertise
# rotates these, so the browser engine is the authoritative path.
API_CANDIDATES = (
    "https://linkvertise.com/api/link/{id}",
    "https://linkvertise.com/api/link/{id}/target",
    "https://linkvertise.net/api/link/{id}",
)

KEYWORDS = (
    "skip", "skip ad", "skip ads", "continue", "next step", "next",
    "get link", "get your link", "unlock", "visit link", "open link",
    "pular", "pule", "pular anuncio", "pular anúncio", "continuar",
    "proximo", "próximo", "ir para o link", "pegar link", "obter link",
    "acessar link", "weiter", "link erhalten", "zum link", "avancer",
    "continuer", "obtenir", "saltar", "siguiente", "obtener enlace",
    "ir al enlace",
)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


@dataclass
class Resolution:
    source: str
    destination: Optional[str] = None
    method: str = "none"
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "destination": self.destination,
            "method": self.method,
            "notes": self.notes,
        }


def is_lv(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == h or host.endswith("." + h) for h in LV_HOSTS)


def is_noise(host: str) -> bool:
    host = host.lower()
    return any(host == h or host.endswith("." + h) for h in NOISE_HOSTS)


def clean_text(raw: str) -> str:
    return (
        raw.replace("\\/", "/")
        .replace("\\u002F", "/")
        .replace("\\u002f", "/")
        .replace("&amp;", "&")
        .replace("\\n", " ")
        .replace("\\r", " ")
    )


def extract_destinations(raw: str, strict: bool = True) -> list[str]:
    """Pull plausible destination URLs out of arbitrary HTML/JSON text."""
    text = clean_text(raw)
    scored: list[tuple[int, str]] = []
    seen: set[str] = set()

    for match in URL_RE.findall(text):
        url = match.rstrip('.,);]}\'"')
        try:
            parsed = urlparse(url)
        except ValueError:
            continue
        host = (parsed.hostname or "").lower()
        if not parsed.scheme.startswith("http") or not host:
            continue
        if is_lv(url):
            continue
        if strict and is_noise(host):
            continue
        path = parsed.path.lower()
        if path.endswith(ASSET_EXT):
            continue
        if any(host == h or host.endswith("." + h) for h in ASSET_HOSTS):
            continue
        if any(word in path for word in NON_DESTINATION_PATH):
            continue

        score = 0
        if parsed.path.strip("/"):
            score += 2
        if parsed.query:
            score += 1
        if url in seen:
            continue
        seen.add(url)
        scored.append((score, url))

    scored.sort(key=lambda item: -item[0])
    return [url for _, url in scored]


def link_ids(url: str) -> list[str]:
    parts = [p for p in urlparse(url).path.split("/") if p]
    return parts


class FastResolver:
    def __init__(self, timeout: int = 10) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": UA,
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        })

    def resolve(self, url: str) -> Resolution:
        result = Resolution(source=url)
        try:
            response = self.session.get(
                url, timeout=self.timeout, allow_redirects=True
            )
        except requests.RequestException as exc:
            result.notes.append(f"fetch failed: {exc}")
            return result

        if not is_lv(response.url):
            result.destination = response.url
            result.method = "http-redirect"
            return result

        page_urls = extract_destinations(response.text)
        if page_urls:
            result.destination = page_urls[0]
            result.method = "html-embedded"
            return result

        for template in API_CANDIDATES:
            for ident in link_ids(url):
                api = template.format(id=ident)
                try:
                    probe = self.session.get(api, timeout=self.timeout)
                except requests.RequestException:
                    continue
                if probe.status_code != 200:
                    continue
                found = extract_destinations(probe.text)
                if found:
                    result.destination = found[0]
                    result.method = f"api-guess:{api}"
                    return result
                result.notes.append(f"api returned no link: {api}")

        result.notes.append("no destination in plain HTTP; browser engine needed")
        return result


GQL_URL = "https://publisher.linkvertise.com/graphql"

GET_CONTENT = """query getContent($i: PublicLinkIdentificationInput!, $t: TaskArgument) {
  getContent(input: $i, task_args: $t) {
    __typename
    ... on ContentAccessTaskSet {
      tasks {
        __typename
        id
        status
        ... on WaitTask { remainingWaitingTime adsTotal }
        ... on AdTask {
          adIndex
          adsTotal
          ads { title completion_token clickout_action { __typename } }
        }
      }
    }
    ... on DetailPageTargetData { type url paste }
  }
}"""

COMPLETE_TASK = """mutation completeTask($i: PublicLinkIdentificationInput!, $id: String!, $t: TaskArgument) {
  completeTask(input: $i, task_id: $id, task_args: $t) {
    __typename
    id
    status
  }
}"""

LINK_INFO = """query getLinkByIdentifier($i: PublicLinkIdentificationInput!) {
  linkByIdentifier(linkIdentificationInput: $i) { target_host target_type title }
}"""


def parse_identifier(url: str) -> Optional[dict]:
    parts = [p for p in urlparse(url).path.split("/") if p]
    if parts and parts[0] == "access":
        parts = parts[1:]
    if len(parts) < 2:
        return None
    return {"userIdAndUrl": {"user_id": parts[0], "url": parts[1]}}


class GraphQLResolver:
    """Drive the real access flow. Ad tasks are completed from server-issued
    completion tokens; a server-side WaitTask cannot be skipped client-side."""

    def __init__(self, timeout: int = 20, wait: bool = False,
                 max_wait: int = 7200) -> None:
        self.timeout = timeout
        self.wait = wait
        self.max_wait = max_wait
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": "https://linkvertise.com",
            "Referer": "https://linkvertise.com/",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        })

    def _post(self, operation: str, query: str, variables: dict) -> dict:
        try:
            response = self.session.post(
                GQL_URL,
                json={"operationName": operation, "variables": variables,
                      "query": query},
                timeout=self.timeout,
            )
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            return {"errors": [{"message": str(exc)}]}

    def resolve(self, url: str) -> Resolution:
        result = Resolution(source=url)
        identifier = parse_identifier(url)
        if not identifier:
            result.notes.append("could not parse user id / url slug")
            return result

        info = self._post("getLinkByIdentifier", LINK_INFO, {"i": identifier})
        link = ((info.get("data") or {}).get("linkByIdentifier") or {})
        if link.get("target_host"):
            result.notes.append(f"target host: {link['target_host']}")
        if link.get("title"):
            result.notes.append(f"title: {link['title']}")

        started = time.monotonic()
        last_remaining = None
        while time.monotonic() - started < self.max_wait:
            args = {"action_id": str(uuid.uuid4())}
            payload = self._post("getContent", GET_CONTENT,
                                 {"i": identifier, "t": args})
            if payload.get("errors"):
                result.notes.append(
                    "getContent: " + str(payload["errors"][0].get("message"))
                )
                return result

            content = (payload.get("data") or {}).get("getContent") or {}
            if content.get("__typename") == "DetailPageTargetData":
                target = content.get("url") or content.get("paste")
                if target:
                    result.destination = target
                    result.method = "graphql-target"
                    return result

            tasks = (content.get("tasks") or [])
            progressed = False
            wait_seconds = 0

            for task in tasks:
                if task.get("__typename") == "AdTask" and task.get("status") == "IN_PROGRESS":
                    ads = task.get("ads") or []
                    token = ads[0].get("completion_token") if ads else None
                    complete_args = dict(args)
                    if token:
                        complete_args["completion_token"] = token
                    done = self._post("completeTask", COMPLETE_TASK, {
                        "i": identifier, "id": task["id"], "t": complete_args,
                    })
                    status = (((done.get("data") or {}).get("completeTask") or {})
                              .get("status"))
                    result.notes.append(f"ad {task['id']}: {status}")
                    if status == "DONE":
                        progressed = True
                elif task.get("__typename") == "WaitTask":
                    remaining = task.get("remainingWaitingTime")
                    if remaining is None or remaining <= 0:
                        done = self._post("completeTask", COMPLETE_TASK, {
                            "i": identifier, "id": task["id"], "t": args,
                        })
                        status = (((done.get("data") or {}).get("completeTask") or {})
                                  .get("status"))
                        result.notes.append(f"wait {task['id']}: {status}")
                        if status == "DONE":
                            progressed = True
                        else:
                            wait_seconds = max(wait_seconds, 30)
                    else:
                        wait_seconds = max(wait_seconds, int(remaining))

            if progressed:
                continue

            if wait_seconds:
                if last_remaining != wait_seconds:
                    result.notes.append(f"server wait remaining: {wait_seconds}s")
                    last_remaining = wait_seconds
                if not self.wait:
                    return result
                time.sleep(min(wait_seconds + 2, 30))
                continue

            if not tasks:
                result.notes.append("no tasks and no target returned")
                return result
            time.sleep(1)

        result.notes.append(f"max wait ({self.max_wait}s) reached")
        return result


class BrowserResolver:
    def __init__(self, headless: bool = True, timeout: int = 45,
                 turbo: bool = True, brave: bool = False,
                 brave_path: Optional[str] = None) -> None:
        self.headless = headless
        self.timeout = timeout
        self.turbo = turbo
        self.brave = brave
        self.brave_path = brave_path

    def init_script(self) -> str:
        turbo = "true" if self.turbo else "false"
        return r"""
(() => {
  window.__lvCap = [];
  try {
    Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
  } catch (e) {}

  const origOpen = window.open;
  window.open = function (u) {
    if (u) window.__lvCap.push(String(u));
    try { return origOpen.call(window, 'about:blank'); } catch (e) { return null; }
  };

  const TURBO = __TURBO__;
  if (TURBO) {
    const st = window.setTimeout, si = window.setInterval;
    window.setTimeout = function (fn, d) {
      return st(fn, Math.min(Number(d) || 0, 120), ...Array.prototype.slice.call(arguments, 2));
    };
    window.setInterval = function (fn, d) {
      return si(fn, Math.min(Number(d) || 0, 120), ...Array.prototype.slice.call(arguments, 2));
    };
  }
})();
""".replace("__TURBO__", turbo)

    @staticmethod
    def click_script() -> str:
        return r"""
(args) => {
  const kws = args.kws;
  const sel = args.sel;
  let clicked = 0;
  for (const el of Array.from(document.querySelectorAll(sel))) {
    const text = ((el.innerText || '') + ' ' + (el.textContent || '')).toLowerCase();
    const cls = (typeof el.className === 'string') ? el.className : '';
    const meta = ((el.id || '') + ' ' + cls).toLowerCase();
    if (!kws.some(k => text.includes(k)) && !kws.some(k => meta.includes(k))) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none' || style.pointerEvents === 'none') continue;
    try { el.click(); clicked++; } catch (e) {}
  }
  document.querySelectorAll('[class*=countdown],[id*=countdown],[class*=timer],[id*=timer]').forEach(el => {
    try {
      if (el.children.length === 0 && el.textContent && /\d/.test(el.textContent)) {
        el.textContent = '00:00';
      }
      el.dispatchEvent(new Event('click', { bubbles: true }));
    } catch (e) {}
  });
  return clicked;
}
"""

    def resolve(self, url: str) -> Resolution:
        from playwright.sync_api import sync_playwright

        result = Resolution(source=url)
        captured: list[str] = []
        api_responses: list = []
        popups: list = []

        with sync_playwright() as pw:
            launch_kwargs = {
                "headless": self.headless,
                "args": [
                    "--disable-blink-features=AutomationControlled",
                    "--disable-infobars",
                    "--no-first-run",
                ],
            }
            if self.brave:
                launch_kwargs["executable_path"] = self.brave_path or find_brave()
            browser = pw.chromium.launch(**launch_kwargs)
            context = browser.new_context(
                user_agent=UA,
                locale="pt-BR",
                viewport={"width": 1366, "height": 768},
            )
            context.add_init_script(self.init_script())

            def on_response(response) -> None:
                try:
                    ctype = response.headers.get("content-type", "")
                    if "json" in ctype or "api" in urlparse(response.url).path:
                        api_responses.append(response)
                except Exception:
                    pass

            def on_page(page) -> None:
                popups.append(page)
                page.on("response", on_response)

            context.on("response", on_response)
            context.on("page", on_page)

            page = context.new_page()
            page.on("response", on_response)

            try:
                page.goto(url, wait_until="domcontentloaded",
                          timeout=self.timeout * 1000)
            except Exception as exc:
                result.notes.append(f"navigation: {exc}")

            deadline = time.monotonic() + self.timeout
            selector = 'button, a, [role="button"], input[type="submit"], div[onclick]'

            while time.monotonic() < deadline:
                try:
                    for candidate in page.evaluate("window.__lvCap || []"):
                        if isinstance(candidate, str) and candidate not in captured:
                            captured.append(candidate)
                except Exception:
                    pass

                while api_responses:
                    response = api_responses.pop(0)
                    try:
                        body = response.text()
                    except Exception:
                        continue
                    for candidate in extract_destinations(body):
                        if candidate not in captured:
                            captured.append(candidate)

                for popup in list(popups):
                    try:
                        popup_url = popup.url
                        if popup_url and popup_url != "about:blank" and not is_lv(popup_url):
                            if popup_url not in captured:
                                captured.append(popup_url)
                    except Exception:
                        pass

                try:
                    current = page.url
                    if current and current != "about:blank" and not is_lv(current):
                        if current not in captured:
                            captured.insert(0, current)
                except Exception:
                    pass

                if captured:
                    ranked = extract_destinations(" ".join(captured), strict=False)
                    result.destination = (ranked or captured)[0]
                    result.method = "browser-network"
                    break

                try:
                    clicks = page.evaluate(
                        self.click_script(),
                        {"kws": list(KEYWORDS), "sel": selector},
                    )
                except Exception:
                    clicks = 0

                page.wait_for_timeout(900 if clicks else 600)

            if not result.destination:
                result.notes.append("timed out before destination appeared")
            context.close()
            browser.close()

        return result


def resolve_one(url: str, args: argparse.Namespace) -> Resolution:
    fast = FastResolver(timeout=min(args.timeout, 12)).resolve(url)
    if fast.destination:
        return fast

    graph = GraphQLResolver(wait=args.wait, max_wait=args.max_wait).resolve(url)
    if graph.destination:
        return graph

    if args.no_browser:
        graph.notes.append("browser engine disabled")
        return graph

    browser = BrowserResolver(
        headless=not args.headed,
        timeout=args.timeout,
        turbo=not args.no_turbo,
        brave=args.brave,
        brave_path=args.brave_path,
    ).resolve(url)
    browser.notes = graph.notes + browser.notes
    return browser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Resolve the final link behind a linkvertise URL."
    )
    parser.add_argument("urls", nargs="*", help="one or more linkvertise URLs")
    parser.add_argument("-f", "--file", help="file with one URL per line")
    parser.add_argument("--no-browser", action="store_true",
                        help="HTTP engine only")
    parser.add_argument("--headed", action="store_true",
                        help="show the browser window")
    parser.add_argument("--brave", action="store_true",
                        help="use installed Brave instead of bundled Chromium")
    parser.add_argument("--brave-path", help="explicit path to brave.exe")
    parser.add_argument("--no-turbo", action="store_true",
                        help="do not accelerate page timers")
    parser.add_argument("--timeout", type=int, default=45,
                        help="browser timeout in seconds (default: 45)")
    parser.add_argument("--wait", action="store_true",
                        help="wait out the server-side timer (default: report only)")
    parser.add_argument("--max-wait", type=int, default=7200,
                        help="maximum seconds to wait (default: 7200)")
    parser.add_argument("--json", action="store_true",
                        help="emit JSON lines")
    parser.add_argument("-o", "--out", help="write destinations to file")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    urls = list(args.urls)
    if args.file:
        with open(args.file, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line and not line.startswith("#"):
                    urls.append(line)

    if not urls:
        parser.error("provide a URL or --file")

    destinations: list[str] = []
    for url in urls:
        result = resolve_one(url, args)
        if result.destination:
            destinations.append(result.destination)
        if args.json:
            print(json.dumps(result.as_dict(), ensure_ascii=False))
        else:
            status = result.destination or "UNRESOLVED"
            print(f"{url}\n  -> {status}  [{result.method}]")
            for note in result.notes:
                print(f"     ! {note}")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(destinations))
            if destinations:
                handle.write("\n")

    return 0 if len(destinations) == len(urls) else 1


if __name__ == "__main__":
    sys.exit(main())
