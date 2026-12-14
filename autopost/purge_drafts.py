"""One-off: permanently delete every Buffer DRAFT in the org (old-style videos, replaced by the new studio pipeline 2026-12-14).
Scheduled and sent posts are not touched. Respects the 15-min rate limit."""
import json, os, sys, time, urllib.request, urllib.error

API = "https://api.buffer.com"
ORG = "6b136d622ed702b2702ec185"
KEY = os.environ.get("BUFFER_API_KEY", "").strip() or sys.exit("Missing BUFFER_API_KEY")

def gql(query, variables=None):
    req = urllib.request.Request(API, data=json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                out = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code == 429:
                print("rate limited, sleeping 120s"); time.sleep(120); continue
            raise
    if out.get("errors"):
        raise RuntimeError(json.dumps(out["errors"])[:800])
    return out["data"]

POSTS = """query P($input: PostsInput!, $after: String) { posts(input: $input, first: 100, after: $after) {
  edges { node { id status channelId } } pageInfo { hasNextPage endCursor } } }"""

def drafts():
    res, after = [], None
    while True:
        d = gql(POSTS, {"input": {"organizationId": ORG, "filter": {"status": ["draft"]}}, "after": after})["posts"]
        res += [e["node"] for e in d["edges"]]
        if not d["pageInfo"]["hasNextPage"]:
            return res
        after = d["pageInfo"]["endCursor"]

# show the delete mutation signature
t = gql("""{ __type(name: "Mutation") { fields { name args { name type { name kind ofType { name } } } } } }""")
for f in t["__type"]["fields"]:
    if "delete" in f["name"].lower() and "post" in f["name"].lower():
        print("mutation:", f["name"], [(a["name"], a["type"]["name"] or a["type"]["ofType"]["name"]) for a in f["args"]])

DEL = """mutation D($input: DeletePostInput!) { deletePost(input: $input) { __typename ... on MutationError { message } } }"""
ds = drafts()
print("drafts found:", len(ds))
if os.environ.get("DRY_RUN") == "1":
    sys.exit(0)
ok = 0
for i, p in enumerate(ds):
    assert p["status"] == "draft"
    r = gql(DEL, {"input": {"id": p["id"]}})["deletePost"]
    if r.get("__typename", "").endswith("Error"):
        print("ERR", p["id"], r); continue
    ok += 1
    if i == 0: print("first delete ->", r)
    time.sleep(6.5)  # stay under 150 requests / 15 min
print("deleted:", ok, "remaining drafts:", len(drafts()))
