#!/usr/bin/env python3
"""
Test script for the ChatGPT Product Matcher Assistant
This script demonstrates how to use the chat endpoint with natural language input.
"""

import requests
import json

# Configuration
CHATGPT_WRAPPER_URL = "http://localhost:8001"
SERVICE_URL = "http://localhost:8000"

def test_chat_endpoint():
    """Test the chat endpoint with various natural language inputs"""
    
    test_cases = [
        {
            "name": "Round Bar Example",
            "message": "I need a 316/316L round bar with 0.25 inch diameter, 12 feet long"
        },
        {
            "name": "Plate Example", 
            "message": "Looking for 316 stainless steel plate, 0.75 inches thick, 4x8 feet"
        },
        {
            "name": "Tubing Example",
            "message": "Need 303 stainless tubing with 0.5 inch outer diameter and 0.25 inch inner diameter"
        },
        {
            "name": "Gauge Plate Example",
            "message": "I want 11 gauge 304 stainless steel plate"
        }
    ]
    
    print("Testing ChatGPT Product Matcher Assistant")
    print("=" * 50)
    
    for test_case in test_cases:
        print(f"\n{test_case['name']}:")
        print(f"Input: {test_case['message']}")
        
        try:
            # Call the chat endpoint
            response = requests.post(
                f"{CHATGPT_WRAPPER_URL}/chat",
                json={
                    "message": test_case["message"],
                    "conversation_history": []
                },
                headers={"Content-Type": "application/json"},
                timeout=30
            )
            
            if response.status_code == 200:
                result = response.json()
                print(f"Response: {result['response']}")
                
                if result.get('structured_data'):
                    print(f"Structured Data: {json.dumps(result['structured_data'], indent=2)}")
                    
            else:
                print(f"Error: {response.status_code} - {response.text}")
                
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")
        
        print("-" * 30)

def test_direct_service():
    """Test the original service directly for comparison"""
    print("\n\nTesting Direct Service Call")
    print("=" * 50)
    
    # Test the original service directly
    test_payload = [{
        "grade": "316/316L",
        "shape": "ROUND_BAR", 
        "thickness": None,
        "quantity": 1,
        "dimensions": {"outer_diameter": 0.25, "length": 144},
        "gauge": None,
        "notes": "Domestic MFG"
    }]
    
    try:
        response = requests.post(
            f"{SERVICE_URL}/match-products",
            json=test_payload,
            headers={"Content-Type": "application/json"},
            timeout=30
        )
        
        if response.status_code == 200:
            result = response.json()
            print("Direct service response:")
            print(json.dumps(result, indent=2))
        else:
            print(f"Direct service error: {response.status_code} - {response.text}")
            
    except requests.exceptions.RequestException as e:
        print(f"Direct service request failed: {e}")

if __name__ == "__main__":
    print("Make sure both services are running:")
    print("1. Original service: python service.py (port 8000)")
    print("2. ChatGPT wrapper: python chatgpt_wrapper.py (port 8001)")
    print("\nAlso ensure OPENAI_API_KEY environment variable is set")
    print("\n" + "="*60)
    
    # Test the chat endpoint
    test_chat_endpoint()
    
    # Test direct service for comparison
    test_direct_service() 