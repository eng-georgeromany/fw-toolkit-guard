#!/usr/bin/env python3
"""One-off: close open [guard] issues created by the first proof run's false
positives (cross-network hash mismatch). Keeps issue #1 (the proof artifact).
Runs inside Actions, where GITHUB_TOKEN has issues: write.
"""
import json, os, urllib.request, urllib.error

REPO = os.environ.get("GITHUB_REPOSITORY", "eng-georgeromany/fw-toolkit-guard")
TOKEN = os.environ["GITHUB_TOKEN"]
UA = "fw-toolkit-guard/1.0"
KEEP = {1}
COMMENT = ("Closing as a false positive from the first manual proof run: the baseline hashes were "
           "recorded from a different network than the GitHub Actions runners, so some vendors served "
           "variant page bodies and the hashes differed without any real content change (a few pages "
           "also block automated fetches outright). The guard script now compares normalized page text "
           "instead of raw bodies before any schedule is enabled.")

def api(method, path, body=None):
    req = urllib.request.Request(
        "https://api.github.com" + path, method=method,
        headers={"Authorization": "Bearer " + TOKEN, "Accept": "application/vnd.github+json",
                 "User-Agent": UA, "X-GitHub-Api-Version": "2022-11-28"},
        data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read() or b"null")

issues = api("GET", "/repos/%s/issues?state=open&per_page=100" % REPO)
closed = skipped = 0
for i in issues:
    n = i["number"]
    if n in KEEP or not i["title"].startswith("[guard]"):
        skipped += 1
        continue
    api("POST", "/repos/%s/issues/%d/comments" % (REPO, n), {"body": COMMENT})
    api("PATCH", "/repos/%s/issues/%d" % (REPO, n), {"state": "closed", "state_reason": "not_planned"})
    closed += 1
    print("closed #%d %s" % (n, i["title"][:70]))
print("cleanup done: %d closed, %d kept" % (closed, skipped))
