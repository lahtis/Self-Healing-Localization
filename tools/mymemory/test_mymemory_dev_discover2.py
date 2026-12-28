"""
MyMemory.dev – search with the POST /v1/search endpoint.

A Zod error revealed that the API expects the field "query" (not "q").
This test tries the correct form and its variations.
"""

import requests

from shl.utils.env_loader import get_env_value

BASE_URL = "https://api.mymemory.dev/v1"
api_key = get_env_value("MYMEMORY_DEV_API_KEY")
space_uuid = "4G9yjBCS1m"
translations_uuid = "NiEqzkKVRs"

if not api_key:
    raise RuntimeError("MYMEMORY_DEV_API_KEY is not configured.")

headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json",
    "Accept": "application/json",
}


def try_post(label, path, payload):
    url = f"{BASE_URL}{path}"
    print(f"\n=== POST {label} ===")
    print(f"URL: {url}")
    print(f"Payload: {payload}")
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=30)
        print(f"Status: {r.status_code}")
        body = r.text
        if not body.strip():
            print("Body: <EMPTY>")
        elif len(body) > 800:
            print(f"Body (first 800): {body[:800]}...")
        else:
            print(f"Body: {body}")
    except requests.exceptions.RequestException as e:
        print("HTTP request failed:", e)


# ----------------------------------------------------------------------
# Basic form based on the Zod error
# ----------------------------------------------------------------------

print("=" * 70)
print("SEARCH: basic form and variations")
print("=" * 70)

try_post("Basic query", "/search", {
    "query": "dokumentaatio",
})

try_post("Query + spaceId", "/search", {
    "query": "dokumentaatio",
    "spaceId": space_uuid,
})

try_post("Query + spaces list", "/search", {
    "query": "dokumentaatio",
    "spaces": [space_uuid],
})


# ----------------------------------------------------------------------
# Try to find own memories with broader search terms
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("SEARCH: broader search terms")
print("=" * 70)

for term in ["mymemory", "api", "note", "surkea", "SHL", "test"]:
    try_post(f"Query: {term}", "/search", {
        "query": term,
        "spaceId": space_uuid,
    })


# ----------------------------------------------------------------------
# Try additional parameters the API may support
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("SEARCH: additional parameters")
print("=" * 70)

try_post("Limit + query", "/search", {
    "query": "mymemory",
    "limit": 50,
})

try_post("Type + query", "/search", {
    "query": "mymemory",
    "type": "note",
})

try_post("Scope + query", "/search", {
    "query": "mymemory",
    "scope": "all",
})

try_post("Without spaceId, broad search", "/search", {
    "query": "mymemory",
})
