import requests
from shl.utils.env_loader import get_env_value

BASE_URL = "https://api.mymemory.dev/v1"
api_key = get_env_value("MYMEMORY_DEV_API_KEY")

if not api_key:
    raise RuntimeError("MYMEMORY_DEV_API_KEY is not configured.")

headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json",
    "Accept": "application/json",
}

# Field names as documented
payload = {
    "spaceName": "SHL Test Space",
    "isPublic": False,
}

# MyMemory.dev – space creation verified to work (2026-09-12)
# NOTE: the /create suffix is required, otherwise 404.
# NOTE: the fields are spaceName and isPublic, not name/description.
# NOTE: the API key goes in the Authorization header, not in a URL parameter.


try:
    response = requests.post(
        f"{BASE_URL}/spaces/create",   # ← Correct endpoint
        headers=headers,
        json=payload,
        timeout=30,
    )
    print("HTTP status:", response.status_code)

    if response.status_code in (200, 201):
        print("Space luotu:")
        print(response.json())
    else:
        print("Virhe:", response.status_code)
        try:
            print("Virheen tiedot:", response.json())
        except ValueError:
            print("Virheen teksti:", response.text)

except requests.exceptions.RequestException as error:
    print("HTTP request failed:", error)
