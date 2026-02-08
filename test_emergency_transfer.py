#!/usr/bin/env python3
"""
Test script for emergency transfer functionality.

Usage:
    python test_emergency_transfer.py

This simulates a Vapi webhook call with an emergency message.
"""

import httpx
import json
import uuid
import sys
import os
import pytest


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration test requires a running local API server",
)

# Configuration
BASE_URL = "http://localhost:8000"
ENDPOINT = "/api/vapi/chat/completions"

# Simulated Vapi payload for emergency test
def create_emergency_payload(message: str = "kedim zehirlendi", include_control_url: bool = True):
    """Create a Vapi-like payload with an emergency message."""
    call_id = f"test-{uuid.uuid4().hex[:8]}"

    payload = {
        "model": "gpt-4o",
        "stream": False,
        "messages": [
            {
                "role": "system",
                "content": "Sen bir veteriner kliniği asistanısın."
            },
            {
                "role": "user",
                "content": message
            }
        ],
        "call": {
            "id": call_id,
            "type": "inboundPhoneCall",
            "customer": {
                "number": "+905551234567",
                "name": "+905551234567"
            },
            "phoneNumber": {
                "number": "+908502425452"  # İstanbul Veteriner Kliniği
            }
        }
    }

    # Add controlUrl for testing the direct control approach
    if include_control_url:
        payload["call"]["monitor"] = {
            "controlUrl": f"https://api.vapi.ai/call/{call_id}/control"
        }

    return payload, call_id


def test_emergency_transfer():
    """Test the emergency transfer flow."""
    print("=" * 60)
    print("🧪 EMERGENCY TRANSFER TEST")
    print("=" * 60)

    # Test 1: Emergency with controlUrl
    print("\n📞 Test 1: Emergency message WITH controlUrl")
    print("-" * 40)

    payload, call_id = create_emergency_payload("kedim zehirlendi", include_control_url=True)

    print(f"Call ID: {call_id}")
    print(f"Message: {payload['messages'][-1]['content']}")
    print(f"Clinic Phone: {payload['call']['phoneNumber']['number']}")
    print(f"Control URL: {payload['call']['monitor']['controlUrl']}")
    print()

    try:
        with httpx.Client(timeout=60.0) as client:
            response = client.post(
                f"{BASE_URL}{ENDPOINT}",
                json=payload,
                headers={"Content-Type": "application/json"}
            )

            print(f"Status Code: {response.status_code}")
            print(f"Response Headers: {dict(response.headers)}")
            print()

            try:
                data = response.json()
                print("Response JSON:")
                print(json.dumps(data, indent=2, ensure_ascii=False))

                # Check if it's an emergency response
                print()
                print("📊 Analysis:")
                if "function_call" in data:
                    func = data.get("function_call", {})
                    print("  - Format: vapi function_call")
                    print(f"  - Tool: {func.get('name')}")
                    print(f"  - Args: {func.get('arguments')}")
                elif "choices" in data:
                    message = data["choices"][0].get("message", {})
                    content = message.get("content", "")
                    tool_calls = message.get("tool_calls", [])
                    print("  - Format: openai tool_calls")
                    print(f"  - Content: {content[:100]}..." if len(content) > 100 else f"  - Content: {content}")
                    print(f"  - Has tool_calls: {len(tool_calls) > 0}")

                    if tool_calls:
                        for tc in tool_calls:
                            func = tc.get("function", {})
                            print(f"  - Tool: {func.get('name')}")
                            print(f"  - Args: {func.get('arguments')}")
                else:
                    print("  - Unknown response format")

            except json.JSONDecodeError:
                print(f"Response Text: {response.text}")

    except httpx.ConnectError:
        print("❌ ERROR: Could not connect to server. Is it running on port 8000?")
        sys.exit(1)
    except Exception as e:
        print(f"❌ ERROR: {e}")
        sys.exit(1)

    print()
    print("=" * 60)
    print("✅ Test complete! Check the server logs for:")
    print("   🚨 Emergency detected - clinic=1, emergency_phone=+905325518077")
    print("   📢 Vapi say command response: ...")
    print("   📞 Vapi transfer command response: ...")
    print("=" * 60)


def test_normal_message():
    """Test a normal (non-emergency) message for comparison."""
    print("\n📞 Test 2: Normal message (for comparison)")
    print("-" * 40)

    payload = {
        "model": "gpt-4o",
        "stream": False,
        "messages": [
            {"role": "system", "content": "Sen bir veteriner kliniği asistanısın."},
            {"role": "user", "content": "Merhaba, randevu almak istiyorum"}
        ],
        "call": {
            "id": f"test-{uuid.uuid4().hex[:8]}",
            "type": "inboundPhoneCall",
            "customer": {"number": "+905551234567"},
            "phoneNumber": {"number": "+908502425452"}
        }
    }

    print(f"Message: {payload['messages'][-1]['content']}")

    try:
        with httpx.Client(timeout=60.0) as client:
            response = client.post(f"{BASE_URL}{ENDPOINT}", json=payload)
            print(f"Status Code: {response.status_code}")

            data = response.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            print(f"Response: {content[:200]}...")

    except Exception as e:
        print(f"❌ ERROR: {e}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Test emergency transfer")
    parser.add_argument("--message", "-m", default="kedim zehirlendi",
                        help="Emergency message to test (default: 'kedim zehirlendi')")
    parser.add_argument("--normal", action="store_true",
                        help="Also test a normal message for comparison")
    parser.add_argument("--no-control-url", action="store_true",
                        help="Test without controlUrl (fallback path)")

    args = parser.parse_args()

    # Run tests
    test_emergency_transfer()

    if args.normal:
        test_normal_message()
