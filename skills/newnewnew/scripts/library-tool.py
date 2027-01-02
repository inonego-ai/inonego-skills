#!/usr/bin/env python3
"""Look up open-source libraries: stars, licence, version, activity and deprecation."""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree
from concurrent.futures import ThreadPoolExecutor
from datetime import date

AGENT = "library-tool/1.0"
TIMEOUT = 20
UNKNOWN = "미확인"
UNCLEAR = (None, "NOASSERTION")
COLUMNS = ("이름", "저장소", "별", "라이선스", "최신 버전", "마지막 수정", "다운로드", "비고")
CRATES_LOCK = threading.Lock()


class CLI(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(3, f"TOOL ERROR: {message}\n")


class LookupFailed(Exception):
    """A lookup that returned no usable answer."""


# ---------------------------------------------------------------- requests


def fetch(url, accept="application/json"):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read()
            # Some NuGet feeds are compressed whether or not the request asks for it.
            return gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
    except urllib.error.HTTPError as error:
        raise LookupFailed(f"HTTP {error.code}") from error
    except OSError as error:
        raise LookupFailed("연결 실패") from error


def fetch_json(url):
    try:
        return json.loads(fetch(url))
    except ValueError as error:
        raise LookupFailed("응답 형식 오류") from error


def github(path):
    """Use the signed-in gh when there is one, otherwise the public API."""
    if shutil.which("gh"):
        try:
            result = subprocess.run(["gh", "api", path], capture_output=True, timeout=TIMEOUT)
            if result.returncode == 0:
                return json.loads(result.stdout)
            code = re.search(rb"HTTP (\d+)", result.stderr)
            if code and code[1] == b"404":
                raise LookupFailed("HTTP 404")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    return fetch_json(f"https://api.github.com/{path}")


# ---------------------------------------------------------------- packages


def quote(name):
    return urllib.parse.quote(name, safe="@")


def crates(name):
    with CRATES_LOCK:  # crates.io asks for at most one request per second.
        data = fetch_json(f"https://crates.io/api/v1/crates/{quote(name)}")
        time.sleep(1)
    crate = data["crate"]
    wanted = crate.get("max_stable_version") or crate["max_version"]
    version = next((v for v in data["versions"] if v["num"] == wanted), {})
    return {
        "license": version.get("license"),
        "version": wanted,
        "released": version.get("created_at"),
        "downloads": f"누적 {crate['downloads']:,}",
        "deprecated": "모든 버전 철회" if crate.get("yanked") else None,
        "urls": [crate.get("repository"), crate.get("homepage")],
    }


def npm(name):
    data = fetch_json(f"https://registry.npmjs.org/{quote(name).replace('/', '%2F')}")
    version = data["dist-tags"]["latest"]
    repository = data.get("repository") or {}
    url = repository if isinstance(repository, str) else repository.get("url") or ""
    if re.fullmatch(r"[\w.-]+/[\w.-]+", url):
        url = f"github.com/{url}"
    licence = data.get("license")
    try:
        count = fetch_json(f"https://api.npmjs.org/downloads/point/last-month/{quote(name)}")
        downloads = f"월 {count['downloads']:,}"
    except (LookupFailed, KeyError):
        downloads = None
    return {
        "license": licence.get("type") if isinstance(licence, dict) else licence,
        "version": version,
        "released": data.get("time", {}).get(version),
        "downloads": downloads,
        "deprecated": data.get("versions", {}).get(version, {}).get("deprecated"),
        "urls": [url.replace("github:", "github.com/"), data.get("homepage")],
    }


def pypi(name):
    data = fetch_json(f"https://pypi.org/pypi/{quote(name)}/json")
    info = data["info"]
    classifiers = [c.split(" :: ")[-1] for c in info.get("classifiers") or []
                   if c.startswith("License ::")]
    licence = info.get("license_expression") or ", ".join(classifiers) or info.get("license")
    # Some packages put the whole licence text in this field.
    licence = licence.strip().splitlines()[0] if licence and licence.strip() else None
    if licence and len(licence) > 80:
        licence = licence[:80] + "… (잘림)"
    links = info.get("project_urls") or {}
    source = [url for key, url in links.items()
              if re.search(r"source|repo|github|\bcode\b(?! of)", key, re.IGNORECASE)]
    files = data.get("urls") or [{}]
    inactive = "Development Status :: 7 - Inactive" in (info.get("classifiers") or [])
    deprecated, unchecked = ("Inactive" if inactive else None), False
    try:
        # Only the simple API states the status the project was given (PEP 792).
        simple = json.loads(fetch(f"https://pypi.org/simple/{quote(name)}/",
                                  "application/vnd.pypi.simple.v1+json"))
        status = (simple.get("project-status") or {}).get("status")
        if status and status != "active":
            deprecated = status
    except (LookupFailed, ValueError, AttributeError):
        unchecked = True
    if info.get("yanked"):
        deprecated = deprecated or "최신 버전 철회"
    return {
        "license": licence,
        "version": info["version"],
        "released": files[0].get("upload_time"),
        "downloads": None,
        "deprecated": deprecated,
        "unchecked": unchecked,
        # A code of conduct often sits in a repository of its own, which is not the source.
        "urls": [*source, info.get("home_page"),
                 *(url for key, url in links.items() if "conduct" not in key.lower())],
    }


def nuget(name):
    key = quote(name.lower())
    index = fetch_json(f"https://api.nuget.org/v3/registration5-gz-semver2/{key}/index.json")
    entry, listed = newest_release(index)
    version = entry["version"].split("+")[0].lower()
    nuspec = fetch(f"https://api.nuget.org/v3-flatcontainer/{key}/{version}/{key}.nuspec", "*/*")
    fields = {node.tag.rsplit("}", 1)[-1]: node for node in ElementTree.fromstring(nuspec).iter()}
    licence = fields.get("license")
    if licence is not None and licence.get("type") == "file":
        licence = f"파일 {licence.text}"
    elif licence is not None:
        licence = licence.text

    deprecated = None if listed else "모든 버전이 목록에서 내려감"
    notice = entry.get("deprecation")
    if notice:
        deprecated = ", ".join(notice.get("reasons") or []) or "이유 없음"
        other = (notice.get("alternatePackage") or {}).get("id")
        if other:
            deprecated += f", 대체: {other}"

    return {
        "license": licence,
        "version": version,
        # An unlisted version carries 1900-01-01 instead of its release date.
        "released": entry.get("published") if listed else None,
        "downloads": None,
        "deprecated": deprecated,
        "urls": [fields["repository"].get("url") if "repository" in fields else None,
                 fields["projectUrl"].text if "projectUrl" in fields else None],
    }


def newest_release(index):
    """The newest listed stable version, then any listed one, then whatever is newest."""
    prerelease = newest = None
    for page in reversed(index["items"]):
        items = page.get("items") or fetch_json(page["@id"])["items"]
        for item in reversed(items):
            entry = item["catalogEntry"]
            newest = newest or entry
            if entry.get("listed") is False:
                continue
            if "-" not in entry["version"].split("+")[0]:
                return entry, True
            prerelease = prerelease or entry
    if prerelease:
        return prerelease, True
    if newest is None:
        raise LookupFailed("버전 없음")
    return newest, False

REGISTRIES = {"crates": crates, "npm": npm, "pypi": pypi, "nuget": nuget}


# ---------------------------------------------------------------- lookup


def repository_of(urls):
    for url in urls:
        match = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+)", url or "")
        if match and match[1] != "sponsors":
            return f"{match[1]}/{match[2].removesuffix('.git')}"
    return None


def normal(licence):
    """Compare SPDX spellings such as `MIT/Apache-2.0` and `Apache-2.0 OR MIT`."""
    return set(re.split(r"\s+or\s+|/|[()\s]+", licence.lower())) - {""}


def look_up(spec):
    kind, name = spec.split(":", 1)
    row = {"name": name, "spec": spec, "repository": None, "url": None, "stars": None,
           "license": None, "package_license": None, "version": None, "released": None,
           "pushed": None, "archived": None, "downloads": None, "deprecated": None,
           "notes": [], "failed": False}
    repository = name if kind == "github" else None

    if kind != "github":
        try:
            package = REGISTRIES[kind](name)
            urls = package.pop("urls")
            repository = repository_of(urls)
            row["package_license"] = package.pop("license")
            row.update(package)
            if row["deprecated"]:
                # Registries let the owner write anything here, line breaks included.
                message = " ".join(str(row["deprecated"]).split())
                row["notes"].append(f"폐기 표시: {message[:120]}")
            if row.pop("unchecked", False):
                row["notes"].append("폐기 표시 미확인")
                row["failed"] = True
            if repository is None:
                other = next((url for url in urls if url), "주소 없음")
                row["notes"].append(f"GitHub 저장소 못 찾음: {other}")
        except (LookupFailed, LookupError, TypeError, ElementTree.ParseError) as error:
            reason = error if isinstance(error, LookupFailed) else "응답 형식 오류"
            row["notes"].append(f"{kind} 조회 실패({reason})")
            row["failed"] = True

    if repository:
        if kind != "github" and not named_after(repository, name):
            row["notes"].append("저장소 이름이 패키지와 다름, 별 공유 확인")
        try:
            data = github(f"repos/{repository}")
            row.update(repository=data["full_name"], url=data["html_url"],
                       stars=data["stargazers_count"], pushed=data["pushed_at"],
                       archived=data["archived"], license=(data["license"] or {}).get("spdx_id"))
            if data["full_name"].lower() != repository.lower():
                row["notes"].append(f"이름 변경: {repository}")
            if data["archived"]:
                row["notes"].append("보관됨")
            if data["fork"]:
                row["notes"].append("포크, 저장소 확인")
            if kind == "github":
                add_release(row)
            add_license_note(row)
        except (LookupFailed, KeyError) as error:
            reason = error if isinstance(error, LookupFailed) else "응답 형식 오류"
            row["notes"].append(f"{repository} 조회 실패({reason})")
            row["failed"] = True
    return row


def add_release(row):
    try:
        release = github(f"repos/{row['repository']}/releases/latest")
        row["version"], row["released"] = release["tag_name"], release["published_at"]
    except (LookupFailed, KeyError) as error:
        if str(error) == "HTTP 404":
            row["notes"].append("GitHub 릴리스 없음")
        else:
            row["notes"].append("GitHub 릴리스 조회 실패")
            row["failed"] = True


def named_after(repository, name):
    """A package named unlike its repository may be one of many that share the stars."""
    def plain(value):
        return re.sub(r"(js|rs)$", "", re.sub(r"[-_.]", "", value.lower()))

    return plain(repository.split("/")[-1]) == plain(name)


def add_license_note(row):
    hosted, packaged = row["license"], row["package_license"]
    if hosted in UNCLEAR:
        row["notes"].append("LICENSE 확인")
    elif not packaged and not row["spec"].startswith("github:"):
        row["notes"].append("패키지에 라이선스 표기 없음(저장소 값), LICENSE 확인")
    elif packaged and not normal(hosted) <= normal(packaged):
        row["notes"].append("라이선스 표기 다름, LICENSE 확인")


# ---------------------------------------------------------------- output


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ") if value not in (None, "") else UNKNOWN


def render(rows):
    print(f"조회일: {date.today().isoformat()}\n")
    print("| " + " | ".join(COLUMNS) + " |")
    print("| --- | --- | ---: | --- | --- | --- | --- | --- |")
    for row in rows:
        licences = list(dict.fromkeys(
            value for value in (row["package_license"], row["license"]) if value))
        version = ", ".join(v for v in (row["version"], (row["released"] or "")[:10]) if v)
        values = (
            cell(row["spec"]),
            f"[{row['repository']}]({row['url']})" if row["repository"] else UNKNOWN,
            cell(f"{row['stars']:,}" if row["stars"] is not None else None),
            cell(" / ".join(licences)),
            cell(version),
            cell((row["pushed"] or "")[:10]),
            cell(row["downloads"]),
            "; ".join(row["notes"]).replace("|", "\\|"),
        )
        print("| " + " | ".join(values) + " |")


def text_of(path):
    data = github(path)
    return base64.b64decode(data["content"]).decode("utf-8", "replace")


# ---------------------------------------------------------------- commands


def run_info(args):
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(look_up, dict.fromkeys(args.specs)))
    rows.sort(key=lambda row: -(row["stars"] if row["stars"] is not None else -1))
    if args.format == "json":
        # ASCII escaping is required for Windows pipes with a non-UTF-8 locale.
        print(json.dumps({"date": date.today().isoformat(), "libraries": rows}, indent=2))
    else:
        render(rows)
    return 1 if any(row["failed"] for row in rows) else 0


def run_search(args):
    # Quoted, or only the first word of a name such as Common Lisp is read as the language.
    query = f'{args.query} language:"{args.language}"' if args.language else args.query
    parameters = urllib.parse.urlencode(
        {"q": query, "sort": "stars", "order": "desc", "per_page": args.limit})
    data = github(f"search/repositories?{parameters}")
    print(f"조회일: {date.today().isoformat()}, 전체 {data['total_count']:,}개 중 별 많은 순\n")
    print("| 저장소 | 별 | 라이선스 | 마지막 수정 | 설명 |\n| --- | ---: | --- | --- | --- |")
    for item in data["items"]:
        licence = (item["license"] or {}).get("spdx_id")
        state = " (보관됨)" if item["archived"] else ""
        print(f"| [{item['full_name']}]({item['html_url']}){state} | "
              f"{item['stargazers_count']:,} | {cell(licence)} | {item['pushed_at'][:10]} | "
              f"{cell((item['description'] or '')[:120])} |")
    return 0


def run_license(args):
    print(text_of(f"repos/{args.repository}/license")[:args.limit])
    return 0


def run_readme(args):
    pattern = re.compile("|".join(map(re.escape, args.words)), re.IGNORECASE)
    lines = text_of(f"repos/{args.repository}/readme").splitlines()
    found = [(number, line.strip()) for number, line in enumerate(lines, 1) if pattern.search(line)]
    for number, line in found[:40]:
        print(f"{number}: {line[:300]}")
    print(f"{len(found)}줄에서 언급" if found else "언급 없음 (지원하지 않는다는 뜻은 아님)")
    return 0


def spec_of(value):
    kind, _, name = value.partition(":")
    if kind not in ("github", *REGISTRIES) or not name:
        raise argparse.ArgumentTypeError(
            f"{value}: github:소유자/저장소, crates:, npm:, pypi:, nuget: 중 하나여야 합니다")
    return repository_spec(name, value) if kind == "github" else value


def repository_spec(name, value=None):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", name):
        raise argparse.ArgumentTypeError(f"{name}: 소유자/저장소 형식이 아닙니다")
    return value or name


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = CLI(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=CLI)

    info = commands.add_parser("info", help="별, 라이선스, 버전, 수정일 표")
    info.add_argument("specs", nargs="+", type=spec_of, metavar="종류:이름")
    info.add_argument("--format", choices=("text", "json"), default="text")
    info.set_defaults(run=run_info)

    search = commands.add_parser("search", help="GitHub에서 별 많은 순으로 찾기")
    search.add_argument("query")
    search.add_argument("--language")
    search.add_argument("--limit", type=int, default=15, choices=range(1, 101), metavar="1-100")
    search.set_defaults(run=run_search)

    licence = commands.add_parser("license", help="LICENSE 원문의 앞부분")
    licence.add_argument("repository", type=repository_spec)
    licence.add_argument("--limit", type=int, default=3000)
    licence.set_defaults(run=run_license)

    readme = commands.add_parser("readme", help="README에서 단어가 나오는 줄")
    readme.add_argument("repository", type=repository_spec)
    readme.add_argument("words", nargs="+")
    readme.set_defaults(run=run_readme)

    args = parser.parse_args()
    try:
        return args.run(args)
    except LookupFailed as error:
        print(f"TOOL ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
