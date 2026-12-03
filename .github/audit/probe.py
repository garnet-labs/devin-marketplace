#!/usr/bin/env python3
"""Unauthenticated liveness probes for marketplace manifests (no credentials sent)."""
import concurrent.futures as cf
import json
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(".")
UA = {"User-Agent": "marketplace-link-audit/1.0"}
PH = re.compile(r"\$\{([^}]*)\}")


def fill(url):
    out = url
    for ref in PH.findall(url):
        if ":-" not in ref:
            return None
        out = out.replace("${" + ref + "}", ref.split(":-", 1)[1])
    return out


def fetch(url, method="GET", headers=None, limit=4000):
    req = urllib.request.Request(url, method=method, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return {"status": r.status, "final": r.geturl(), "body": (r.read() if limit is None else r.read(limit)).decode("utf-8", "replace")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "final": e.geturl(), "body": e.read(600).decode("utf-8", "replace")}
    except Exception as e:  # DNS, TLS, timeout
        return {"status": None, "error": f"{type(e).__name__}: {e}"}


def page(url):
    r = fetch(url, "HEAD")
    if r.get("status") in (403, 405, 404, None) or (r.get("status") or 0) >= 500:
        g = fetch(url)
        g["head_status"] = r.get("status")
        r = g
    r.pop("body", None)
    return r


def mcp(url):
    r = fetch(url, headers={"Accept": "application/json, text/event-stream"})
    r["body"] = (r.get("body") or "")[:200]
    return r


def npm(spec):
    name = spec
    if spec.startswith("@"):
        scope, rest = spec[1:].split("/", 1)
        name = "@" + scope + "/" + rest.split("@", 1)[0]
    else:
        name = spec.split("@", 1)[0]
    r = fetch("https://registry.npmjs.org/" + name.replace("/", "%2f"), limit=None)
    if r.get("status") != 200:
        return {"pkg": name, "status": r.get("status")}
    d = json.loads(r["body"])
    latest = d.get("dist-tags", {}).get("latest")
    v = d.get("versions", {}).get(latest, {})
    return {"pkg": name, "status": 200, "latest": latest, "modified": d.get("time", {}).get(latest),
            "deprecated": v.get("deprecated"), "repository": (v.get("repository") or {}).get("url") if isinstance(v.get("repository"), dict) else v.get("repository")}


def pypi(spec):
    name = re.split(r"[@=<>]", spec, 1)[0]
    d = json.load(urllib.request.urlopen(urllib.request.Request(f"https://pypi.org/pypi/{name}/json", headers=UA), timeout=30))
    info = d["info"]
    return {"pkg": name, "status": 200, "latest": info["version"], "yanked": info.get("yanked"),
            "released": (d["urls"][0]["upload_time"] if d.get("urls") else None)}


def pypi_safe(spec):
    try:
        return pypi(spec)
    except urllib.error.HTTPError as e:
        return {"pkg": spec, "status": e.code}


def docker(image):
    ref, _, tag = image.partition(":")
    tag = tag or "latest"
    host = ref.split("/", 1)[0] if "." in ref.split("/", 1)[0] else "docker.io"
    repo = ref if host != "docker.io" or "/" in ref else "library/" + ref
    if host != "docker.io":
        repo = ref.split("/", 1)[1]
    acc = ",".join([
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ])
    out = {"image": image, "registry": host}
    try:
        if host == "docker.io":
            tok = json.load(urllib.request.urlopen(
                f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull", timeout=20))["token"]
            base = "https://registry-1.docker.io"
            hub = fetch(f"https://hub.docker.com/v2/repositories/{repo}/tags/{tag}", limit=None)
            if hub.get("status") == 200:
                h = json.loads(hub["body"])
                out["tag_last_updated"] = h.get("last_updated")
            out["hub_tag_status"] = hub.get("status")
        elif host == "ghcr.io":
            tok = json.load(urllib.request.urlopen(f"https://ghcr.io/token?scope=repository:{repo}:pull", timeout=20))["token"]
            base = "https://ghcr.io"
        else:
            tok, base = None, f"https://{host}"
        h = {"Accept": acc, **({"Authorization": "Bearer " + tok} if tok else {})}
        req = urllib.request.Request(f"{base}/v2/{repo}/manifests/{tag}", method="HEAD", headers={**UA, **h})
        with urllib.request.urlopen(req, timeout=20) as r:
            out["manifest_status"] = r.status
            out["digest"] = r.headers.get("Docker-Content-Digest")
    except urllib.error.HTTPError as e:
        out["manifest_status"] = e.code
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def image_of(args):
    skip_next = False
    for i, a in enumerate(args[1:], 1):
        if skip_next:
            skip_next = False
            continue
        if a in ("-e", "--env", "-v", "--name", "--volume", "-p", "--network", "--security-opt", "--user"):
            skip_next = True
            continue
        if a.startswith("-"):
            continue
        return a
    return None


def main():
    root = json.loads((ROOT / ".devin-plugin/plugin.json").read_text())
    jobs = {}
    for slug_dir in sorted((ROOT / "plugins").iterdir()):
        m = json.loads((slug_dir / ".devin-plugin/plugin.json").read_text())
        s = slug_dir.name
        for k in ("homepage", "repository"):
            if m.get(k):
                jobs[(s, k, m[k])] = (page, m[k])
        if isinstance(m.get("logo"), str) and m["logo"].startswith("https://"):
            jobs[(s, "logo", m["logo"])] = (page, m["logo"])
        for name, c in (m.get("mcpServers") or {}).items():
            if "url" in c:
                u = fill(c["url"])
                if u:
                    jobs[(s, "mcp_url", u)] = (mcp, u)
                for o in c.get("urlOptions") or []:
                    jobs[(s, "mcp_urlOption", o["url"])] = (mcp, o["url"])
                continue
            cmd, args = c["command"], c.get("args", [])
            if cmd == "npx":
                pkg = next(a for a in args if not a.startswith("-"))
                jobs[(s, "npm", pkg)] = (npm, pkg)
            elif cmd == "uvx":
                it = iter(args)
                pkg = None
                for a in it:
                    if a == "--exclude-newer":
                        next(it)
                        continue
                    if not a.startswith("-"):
                        pkg = a
                        break
                jobs[(s, "pypi", pkg)] = (pypi_safe, pkg)
            elif cmd == "docker":
                img = image_of(args)
                jobs[(s, "docker", img)] = (docker, img)
            elif cmd == "pipx":
                spec = args[args.index("--spec") + 1]
                url = spec[len("git+"):]
                r = subprocess.run(["git", "ls-remote", url, "HEAD"], capture_output=True, text=True, timeout=60)
                jobs[(s, "git", url)] = (lambda u, r=r: {"rc": r.returncode, "head": r.stdout.split()[:1]}, url)
    results = []
    with cf.ThreadPoolExecutor(16) as ex:
        futs = {ex.submit(fn, arg): key for key, (fn, arg) in jobs.items()}
        for f in cf.as_completed(futs):
            s, kind, target = futs[f]
            try:
                res = f.result()
            except Exception as e:
                res = {"error": f"{type(e).__name__}: {e}"}
            results.append({"slug": s, "kind": kind, "target": target, **res})
    results.sort(key=lambda r: (r["kind"], r["slug"], r["target"]))
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
