"""
Test: MyMemory.dev – retrieving a memory.

Tries to retrieve a previously stored memory (id: add-124-oanTc7pWNB)
through several endpoints, because the documentation does not say which
one is correct.

Prints the result of every attempt so you can see what works.
"""

import requests

from shl.utils.env_loader import get_env_value

BASE_URL = "https://api.mymemory.dev/v1"
api_key = get_env_value("MYMEMORY_DEV_API_KEY")
space_uuid = "4G9yjBCS1m"
memory_id = "add-124-oanTc7pWNB"   # the memory stored just before

if not api_key:
    raise RuntimeError("MYMEMORY_DEV_API_KEY is not configured.")

headers = {
    "Authorization": f"Bearer {api_key}",
    "Accept": "application/json",
}


def try_get(label, url, params=None):
    """Send a GET request and print the result."""
    print(f"\n--- {label} ---")
    print(f"URL: {url}")
    if params:
        print(f"Params: {params}")
    try:
        r = requests.get(url, headers=headers, params=params, timeout=30)
        print("Status:", r.status_code)
        print("Content-Type:", r.headers.get("Content-Type"))
        print("Body (repr):", repr(r.text))
        if r.status_code == 200 and r.text.strip():
            try:
                print("JSON:", r.json())
            except ValueError:
                pass
    except requests.exceptions.RequestException as e:
        print("HTTP request failed:", e)


# ----------------------------------------------------------------------
# Attempt 1: Get the memory directly by ID
# ----------------------------------------------------------------------
try_get(
    "Get memory by ID",
    f"{BASE_URL}/memories/{memory_id}",
)


# ----------------------------------------------------------------------
# Attempt 2: Find it with a text search
# ----------------------------------------------------------------------
try_get(
    "Find with text search",
    f"{BASE_URL}/memories/search",
    params={"q": "dokumentaatio", "spaceId": space_uuid},
)


# ----------------------------------------------------------------------
# Attempt 3: List all memories in the space
# ----------------------------------------------------------------------
try_get(
    "List memories in the space",
    f"{BASE_URL}/spaces/{space_uuid}/memories",
)


# ----------------------------------------------------------------------
# Attempt 4: List all memories (without a space filter)
# ----------------------------------------------------------------------
try_get(
    "List all memories",
    f"{BASE_URL}/memories",
)


# ----------------------------------------------------------------------
# Attempt 5: /v1/get (same style as /v1/add)
# ----------------------------------------------------------------------
try_get(
    "Get with the /get endpoint",
    f"{BASE_URL}/get",
    params={"spaces": [space_uuid]},
)
