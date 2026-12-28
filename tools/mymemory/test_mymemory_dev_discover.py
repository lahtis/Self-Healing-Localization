"""
MyMemory.dev – tool for investigating gaps in the documentation.

Systematically tries different endpoints, parameters and HTTP methods
to find out how the API actually works.

Each test is independent – one failure does not stop the others.
Results are printed clearly to show what works and what does not.
"""

import requests

from shl.utils.env_loader import get_env_value

BASE_URL = "https://api.mymemory.dev/v1"
api_key = get_env_value("MYMEMORY_DEV_API_KEY")
space_uuid = "4G9yjBCS1m"
memory_id = "add-124-oanTc7pWNB"

if not api_key:
    raise RuntimeError("MYMEMORY_DEV_API_KEY is not configured.")

headers = {
    "Authorization": f"Bearer {api_key}",
    "Accept": "application/json",
}

json_headers = {
    **headers,
    "Content-Type": "application/json",
}


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def try_get(label, path, params=None):
    """Send a GET request and print the result."""
    url = f"{BASE_URL}{path}"
    print(f"\n=== GET {label} ===")
    print(f"URL: {url}")
    if params:
        print(f"Params: {params}")
    try:
        r = requests.get(url, headers=headers, params=params, timeout=30)
        _print_result(r)
    except requests.exceptions.RequestException as e:
        print("HTTP request failed:", e)


def try_post(label, path, payload):
    """Send a POST request and print the result."""
    url = f"{BASE_URL}{path}"
    print(f"\n=== POST {label} ===")
    print(f"URL: {url}")
    print(f"Payload: {payload}")
    try:
        r = requests.post(url, headers=json_headers, json=payload, timeout=30)
        _print_result(r)
    except requests.exceptions.RequestException as e:
        print("HTTP request failed:", e)


def _print_result(r):
    """Print the result in a consistent format."""
    print(f"Status: {r.status_code}")
    body = r.text
    if not body.strip():
        print("Body: <EMPTY>")
        return
    # Truncate long responses
    if len(body) > 500:
        print(f"Body (first 500 characters): {body[:500]}...")
    else:
        print(f"Body: {body}")


# ----------------------------------------------------------------------
# TEST A: List filtering and pagination
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("TEST A: List filtering and pagination")
print("=" * 70)

try_get("List all (default)", "/memories")
try_get("List only type note", "/memories", {"type": "note"})
try_get("List only type page", "/memories", {"type": "page"})
try_get("List with a higher limit", "/memories", {"limit": 100})
try_get("List type=note&limit=100", "/memories", {"type": "note", "limit": 100})


# ----------------------------------------------------------------------
# TEST B: Search with the POST method
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("TEST B: Search with the POST method")
print("=" * 70)

try_post("Search POST /memories/search", "/memories/search", {
    "q": "dokumentaatio",
    "spaceId": space_uuid,
})

try_post("Search POST /search", "/search", {
    "q": "dokumentaatio",
    "spaceId": space_uuid,
})

try_post("Search POST /memories/search without spaceId", "/memories/search", {
    "q": "dokumentaatio",
})


# ----------------------------------------------------------------------
# TEST C: Search parameter variations with the GET method
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("TEST C: Search parameter variations")
print("=" * 70)

try_get("Search q + space", "/memories/search", {"q": "dokumentaatio", "spaceId": space_uuid})
try_get("Search with the query parameter", "/memories/search", {"query": "dokumentaatio", "spaceId": space_uuid})
try_get("Search with the text parameter", "/memories/search", {"text": "dokumentaatio", "spaceId": space_uuid})
try_get("Search with a spaces list", "/memories/search", {"q": "dokumentaatio", "spaces": space_uuid})
try_get("Search q only", "/memories/search", {"q": "dokumentaatio"})
try_get("Search spaceId only", "/memories/search", {"spaceId": space_uuid})


# ----------------------------------------------------------------------
# TEST D: Space-specific searches
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("TEST D: Space-specific searches")
print("=" * 70)

try_get("Space + /content", f"/spaces/{space_uuid}/content")
try_get("Space + /items", f"/spaces/{space_uuid}/items")
try_get("Space as is", f"/spaces/{space_uuid}")
try_get("List all spaces", "/spaces")


# ----------------------------------------------------------------------
# TEST E: Memory update and metadata
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("TEST E: Memory retrieval and metadata")
print("=" * 70)

try_get("Get memory by ID", f"/memories/{memory_id}")
try_get("Get memory with the /content path", f"/memories/{memory_id}/content")


# ----------------------------------------------------------------------
# Summary
# ----------------------------------------------------------------------

print("\n" + "=" * 70)
print("INVESTIGATION COMPLETE")
print("=" * 70)
print(
    "\nInterpret the results of the tests above:\n"
    "  - Status 200 + body   → the endpoint works\n"
    "  - Status 200 + empty  → the endpoint exists, but the parameters are wrong\n"
    "  - Status 404          → the endpoint does not exist\n"
    "  - Status 401          → the API key is not valid\n"
    "  - Status 400          → the parameters are wrong\n"
)
