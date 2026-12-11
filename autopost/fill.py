"""Moves Buffer drafts into free schedule slots (Buffer allows 10 scheduled posts per channel).
Runs on GitHub Actions; needs the repo secret BUFFER_API_KEY. Reads autopost/schedule.json."""
import json, os, sys, urllib.request, datetime as dt

API = "https://api.buffer.com"
ORG = "6b136d622ed702b2702ec185"
CH = {"tt": "6b136da78541f09ecb4e423a", "ig": "6b1634225ead0a865d3e65a4", "yt": "6b136dc48541f09ecb4e42e7"}
LIMIT = 10
KEY = os.environ.get("BUFFER_API_KEY", "").strip()
if not KEY:
    sys.exit("Missing BUFFER_API_KEY secret")

def gql(query, variables=None):
    req = urllib.request.Request(API, data=json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.load(r)
    if out.get("errors"):
        raise RuntimeError(json.dumps(out["errors"])[:800])
    return out["data"]

POSTS = """query P($input: PostsInput!, $after: String) { posts(input: $input, first: 100, after: $after) {
  edges { node { id dueAt status channelId } } pageInfo { hasNextPage endCursor } } }"""

def posts(status):
    res, after = [], None
    while True:
        d = gql(POSTS, {"input": {"organizationId": ORG, "filter": {"status": [status]}}, "after": after})["posts"]
        res += [e["node"] for e in d["edges"]]
        if not d["pageInfo"]["hasNextPage"]:
            return res
        after = d["pageInfo"]["endCursor"]

EDIT = """mutation E($input: EditPostInput!) { editPost(input: $input) {
  __typename ... on PostActionSuccess { post { id dueAt status } } ... on MutationError { message } } }"""

def main():
    now = dt.datetime.now(dt.timezone.utc)
    sched = json.load(open(os.path.join(os.path.dirname(__file__), "schedule.json")))
    scheduled = posts("scheduled")
    drafts = {p["id"] for p in posts("draft")}
    free = {k: LIMIT - sum(1 for p in scheduled if p["channelId"] == cid) for k, cid in CH.items()}
    print("free slots:", free, "| drafts:", len(drafts))
    done = 0
    for row in sched:  # chronological
        due = dt.datetime.fromisoformat(row["due"])
        if due <= now + dt.timedelta(minutes=20):
            continue
        for k in ("tt", "ig", "yt"):
            pid = row.get(k)
            if not pid or pid not in drafts or free[k] <= 0:
                continue
            r = gql(EDIT, {"input": {"id": pid, "saveToDraft": False, "mode": "customScheduled", "dueAt": row["due"]}})["editPost"]
            ok = r.get("__typename") == "PostActionSuccess"
            print(("OK  " if ok else "ERR ") + row["due"], k, row["name"], "" if ok else r.get("message"))
            if ok:
                free[k] -= 1; done += 1
            elif r.get("__typename") == "LimitReachedError":
                free[k] = 0
    # skipped past slots: drafts whose time already passed get pushed to the end later, so report them
    late = [r["name"] for r in sched if dt.datetime.fromisoformat(r["due"]) <= now and any(r.get(k) in drafts for k in ("tt", "ig", "yt"))]
    if late:
        print("WARNING: these drafts missed their time:", ", ".join(late))
    print("scheduled now:", done)

main()
