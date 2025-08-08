import os
import json
import requests
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
import uvicorn

# FastAPI app for the ChatGPT wrapper
app = FastAPI(title="ChatGPT Product Matcher Assistant")

# Pydantic models
class ChatRequest(BaseModel):
    message: str = Field(..., description="Natural language description of the product you want to match")
    conversation_history: Optional[List[Dict[str, str]]] = Field(default_factory=list, description="Previous conversation messages")

class ChatResponse(BaseModel):
    response: str = Field(..., description="Natural language response from the assistant")
    structured_data: Optional[Dict[str, Any]] = Field(None, description="Structured data sent to the service")
    service_response: Optional[Dict[str, Any]] = Field(None, description="Raw response from the product matching service")

def extract_structured_data(user_message: str, conversation_history: List[Dict[str, str]] = None) -> Dict[str, Any]:
    """Mock function that returns test structured data"""
    # Return a mock response for testing
    return {
        "grade": "316H",
        "shape": "PLATE",
        "thickness": 0.75,
        "quantity": 1,
        "dimensions": {
            "width": 96,
            "length": 144
        },
        "notes": ""
    }

@app.post("/gpt-only", response_model=Dict[str, Any])
async def gpt_only_endpoint(request: ChatRequest):
    """Endpoint that returns only the GPT/Assistant response without calling the product service"""
    
    try:
        # Get only the structured data from GPT/Assistant
        structured_data = extract_structured_data(request.message, request.conversation_history)
        
        # Return in array format
        return {
            "message": request.message,
            "gpt_response": [structured_data] if structured_data else [],
            "success": bool(structured_data),
            "timestamp": "2024-01-15T10:30:00Z"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "ChatGPT Product Matcher Assistant"}

if __name__ == "__main__":
    uvicorn.run("chatgpt_wrapper_test:app", host="0.0.0.0", port=8001, reload=True) 