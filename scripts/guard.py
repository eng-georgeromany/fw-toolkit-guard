#!/usr/bin/env python3
"""Guard: watch the public vendor doc pages cited by George FW Toolkit.

Reads watchlist.json, fetches each URL read-only, hashes the body, and compares
with the stored hash. First sight of a page records its hash without an issue.
A changed hash (or 2 consecutive fetch failures) opens or updates one GitHub
issue per URL. It never touches the site, the registry, or anything else.
"""
import json, os, re, sys, hashlib, urllib.request, urllib.error, time

def normalize(body):
    """Reduce a page body to its stable text: drop scripts, styles, comments and
    markup, collapse whitespace. Raw-body hashes fire on CDN/network variants;
    the visible text is what a doc edit actually changes."""
    s = body.decode("utf-8", "ignore")
    s = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", s)
    s = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", s)
    s = re.sub(r"(?is)<!--.*?-->", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().encode()

REPO = os.environ.get("GITHUB_REPOSITORY", "eng-georgeromany/fw-toolkit-guard")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
UA = "fw-toolkit-guard/1.0 (doc watch; contact: eng-georgeromany)"
MAX_FETCH = int(os.environ.get("GUARD_MAX_FETCH", "0")) or None  # testing aid

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()

def api(method, path, body=None):
    req = urllib.request.Request(
        "https://api.github.com" + path,
        method=method,
        headers={"Authorization": "Bearer " + TOKEN,
                 "Accept": "application/vnd.github+json",
                 "User-Agent": UA,
                 "X-GitHub-Api-Version": "2022-11-28"},
        data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        print("api %s %s -> %s %s" % (method, path, e.code, e.read()[:200]), file=sys.stderr)
        return None

def issue_title(url):
    return "[guard] doc page changed: " + url

def find_open_issue(url):
    q = "repo:%s is:issue is:open in:title %s" % (REPO, issue_title(url))
    r = api("GET", "/search/issues?q=" + urllib.parse.quote(q))
    items = (r or {}).get("items") or []
    return items[0]["number"] if items else None

def report(url, text):
    if not TOKEN:
        print("no GITHUB_TOKEN; would report: %s %s" % (url, text))
        return
    n = find_open_issue(url)
    if n:
        api("POST", "/repos/%s/issues/%s/comments" % (REPO, n),
            {"body": text + "\n\n(guard run " + RUN_ID + ")"})
        print("updated issue #%s for %s" % (n, url))
    else:
        r = api("POST", "/repos/%s/issues" % REPO,
                {"title": issue_title(url), "body": text + "\n\n(guard run " + RUN_ID + ")",
                 "labels": ["guard"]})
        print("opened issue %s for %s" % ((r or {}).get("number"), url))

RUN_ID = os.environ.get("GITHUB_RUN_ID", "local-" + str(int(time.time())))

def main():
    wl = json.load(open("watchlist.json"))
    entries = wl["entries"][:MAX_FETCH] if MAX_FETCH else wl["entries"]
    changed = failed = recorded = 0
    for e in entries:
        url = e["url"]
        if e.get("unwatchable"):
            print("skipped (unwatchable): %s" % url)
            continue
        try:
            # Fetch twice, seconds apart. If the page cannot even agree with itself
            # inside one run (rotating counters, A/B content), hashing cannot watch it.
            h1 = hashlib.sha256(normalize(fetch(url))).hexdigest()
            time.sleep(3)
            h2 = hashlib.sha256(normalize(fetch(url))).hexdigest()
            e["fail_count"] = 0
            if h1 != h2:
                e["vol_runs"] = e.get("vol_runs", 0) + 1
                print("volatile this run (%s in a row), not compared: %s" % (e["vol_runs"], url))
                continue
            e["vol_runs"] = 0
            h = h1
            if e["sha256"] is None:
                e["sha256"] = h
                e["last_seen"] = time.strftime("%Y-%m-%d")
                recorded += 1
            elif e["sha256"] == h:
                e.pop("pending", None)
            else:
                # A change must show the SAME new hash on two consecutive runs before
                # it is reported: real edits stay changed; edge/A-B variants flap.
                if e.get("pending") == h:
                    old, e["sha256"] = e["sha256"], h
                    e.pop("pending", None)
                    e["last_seen"] = time.strftime("%Y-%m-%d")
                    changed += 1
                    report(url, "The cited page changed (confirmed identical on two consecutive runs).\n\n- URL: %s\n- old hash: `%s`\n- new hash: `%s`\n- first checked: %s\n\nSomeone should re-read the page and decide whether the site's commands or registry need an update. Nothing was changed automatically."
                           % (url, old[:16], h[:16], e.get("first_checked", "?")))
                else:
                    e["pending"] = h
                    print("change pending confirmation next run: %s" % url)
        except Exception as ex:
            e["fail_count"] = e.get("fail_count", 0) + 1
            print("fetch failed (%s) %s: %s" % (e["fail_count"], url, ex))
            if e["fail_count"] >= 2:
                failed += 1
                e["fail_count"] = 0
                report(url, "Fetching this cited page failed 2 runs in a row.\n\n- URL: %s\n- last error: %s\n\nCheck whether the page moved; update the site's source link if so."
                       % (url, ex))
    json.dump(wl, open("watchlist.json", "w"), indent=1)
    print("done: %d pages, %d first-recorded, %d changed, %d failed-2x"
          % (len(entries), recorded, changed, failed))

if __name__ == "__main__":
    import urllib.parse
    main()
