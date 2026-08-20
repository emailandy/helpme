import json
import os
import subprocess
import httpx

def get_bearer_token() -> str:
    # Try gcloud auth print-access-token first or google.auth
    try:
        res = subprocess.run(
            ["gcloud", "auth", "print-access-token"],
            capture_output=True,
            text=True,
            check=True
        )
        token = res.stdout.strip()
        if token:
            return token
    except Exception as e:
        print(f"gcloud error: {e}")

    try:
        import google.auth
        from google.auth.transport.requests import Request
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        credentials.refresh(Request())
        return credentials.token
    except Exception as e:
        print(f"google.auth error: {e}")
        raise RuntimeError("Could not obtain Google Cloud authentication token.")

def test_claude_endpoint(model_name: str = "claude-opus-5"):
    endpoint = os.environ.get("VERTEX_ENDPOINT", "aiplatform.googleapis.com")
    location_id = os.environ.get("VERTEX_LOCATION_ID", "global")
    project_id = os.environ.get("VERTEX_PROJECT_ID", "nodepeel")
    model_id = os.environ.get("VERTEX_MODEL_ID", model_name)
    method = os.environ.get("VERTEX_METHOD", "rawPredict")

    url = f"https://{endpoint}/v1/projects/{project_id}/locations/{location_id}/publishers/anthropic/models/{model_id}:{method}"
    print(f"\n--- Testing Model: {model_id} ---")
    print(f"Target URL: {url}")

    token = get_bearer_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8"
    }

    payload = {
        "anthropic_version": "vertex-2023-10-16",
        "max_tokens": 128,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Hello! Reply with 'Vertex Claude connection successful!' and nothing else."
                    }
                ]
            }
        ]
    }

    print("Sending test request...")
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        print(f"Status code: {resp.status_code}")
        print("Response body:")
        print(resp.text)

if __name__ == "__main__":
    test_claude_endpoint()
