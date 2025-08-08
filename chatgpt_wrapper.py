import os
import json
import requests
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
import uvicorn
from openai import OpenAI

# Initialize OpenAI client
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

# Configuration
SERVICE_URL = os.environ.get("SERVICE_URL", "http://localhost:8000")
ASSISTANT_ID = os.environ.get("OPENAI_ASSISTANT_ID")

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

# Note: System prompt is configured in the OpenAI Assistant on the platform

def ensure_required_fields(data: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure all required fields for ProductRequest are present with default values"""
    # Default values for required fields
    defaults = {
        "grade": None,
        "shape": None,
        "thickness": None,
        "quantity": None,
        "dimensions": {},
        "gauge": None,
        "notes": None,
        "needs_clarification": False,
        "clarification_prompt": None
    }
    
    # Merge with provided data, keeping provided values
    result = defaults.copy()
    result.update(data)
    
    # Ensure dimensions is a dict
    if result["dimensions"] is None:
        result["dimensions"] = {}
    
    # Handle quantity field - convert "NO DATA" to None, ensure it's an integer or None
    if result["quantity"] == "NO DATA" or result["quantity"] == "":
        result["quantity"] = None
    elif result["quantity"] is not None:
        try:
            result["quantity"] = int(result["quantity"])
        except (ValueError, TypeError):
            result["quantity"] = None
    
    print(f"DEBUG: Ensured required fields: {json.dumps(result, indent=2)}")
    return result

def get_default_company_data() -> Dict[str, Any]:
    """Get default company data structure"""
    return {
        "company_type": "NO DATA",
        "id": "NO DATA",
        "name": "NO DATA",
        "address_type": "NO DATA",
        "city": "NO DATA",
        "state": [],
        "zip": "NO DATA",
        "contact_person": "NO DATA",
        "Shipping_date": "NO DATA",
        "Order_date": "NO DATA",
        "Promised_date": "NO DATA",
        "Delivery_Date": "NO DATA",
        "display_name": "NO DATA",
        "is_company": "NO DATA",
        "reference": "NO DATA",
        "states": [],
        "phone": "NO DATA",
        "email": "NO DATA",
        "website": "NO DATA",
        "street": "NO DATA"
    }

def fetch_product_by_internal_ref(internal_ref: str) -> Dict[str, Any]:
    """Fetch complete product data from catalog by internal reference"""
    try:
        # Call the service to get product details by internal reference
        response = requests.get(
            f"{SERVICE_URL}/product/{internal_ref}",
            headers={"Content-Type": "application/json"},
            timeout=30
        )
        
        if response.status_code == 200:
            catalog_data = response.json()
            
            # Map catalog fields to expected response format
            mapped_data = {}
            if "error" not in catalog_data:
                # Map variant type
                if "Variant Type" in catalog_data:
                    mapped_data["variant_type"] = catalog_data["Variant Type"]
                
                # Map cost
                if "Cost" in catalog_data:
                    mapped_data["cost"] = catalog_data["Cost"]
                
                # Map weight fields
                if "Weight/Sqft" in catalog_data:
                    mapped_data["weight_per_sqft"] = catalog_data["Weight/Sqft"]
                if "Weight/Ft" in catalog_data:
                    mapped_data["weight_per_ft"] = catalog_data["Weight/Ft"]
                
                # Map other catalog fields (only if not already present)
                if "Product" in catalog_data:
                    mapped_data["name"] = catalog_data["Product"]
                if "Display Name" in catalog_data:
                    mapped_data["display_name"] = catalog_data["Display Name"]
                if "Product Desc" in catalog_data:
                    mapped_data["specs"] = catalog_data["Product Desc"]
                if "Unit of Measure" in catalog_data:
                    mapped_data["unit"] = catalog_data["Unit of Measure"]
                
                # Add catalog-specific fields that might not be in the original data
                for key, value in catalog_data.items():
                    if key not in ["Product", "Display Name", "Product Desc", "Unit of Measure"]:
                        mapped_data[key] = value
            
            return mapped_data
        else:
            print(f"DEBUG: Failed to fetch product data for {internal_ref}: {response.status_code}")
            return {}
            
    except requests.exceptions.RequestException as e:
        print(f"DEBUG: Error fetching product data for {internal_ref}: {e}")
        return {}

def extract_structured_data(user_message: str, conversation_history: List[Dict[str, str]] = None) -> Dict[str, Any]:
    """Use OpenAI Assistant to extract structured data from natural language input"""
    
    print(f"DEBUG: extract_structured_data called with message: {user_message}")
    print(f"DEBUG: ASSISTANT_ID is set: {bool(ASSISTANT_ID)}")
    
    if not ASSISTANT_ID:
        print("Warning: OPENAI_ASSISTANT_ID not set, falling back to chat completions")
        return extract_structured_data_fallback(user_message, conversation_history)
    
    try:
        # Create a thread
        thread = client.beta.threads.create()
        
        # Add the user message to the thread
        client.beta.threads.messages.create(
            thread_id=thread.id,
            role="user",
            content=user_message
        )
        
        # Run the assistant
        run = client.beta.threads.runs.create(
            thread_id=thread.id,
            assistant_id=ASSISTANT_ID
        )
        
        # Wait for the run to complete
        while True:
            run_status = client.beta.threads.runs.retrieve(
                thread_id=thread.id,
                run_id=run.id
            )
            
            if run_status.status == 'completed':
                break
            elif run_status.status == 'failed':
                print(f"Assistant run failed: {run_status.last_error}")
                return {}
            elif run_status.status == 'requires_action':
                print("Assistant requires action - not supported in this implementation")
                return {}
            
            import time
            time.sleep(1)
        
        # Get the assistant's response
        messages = client.beta.threads.messages.list(thread_id=thread.id)
        
        # Find the assistant's response (most recent message from assistant)
        assistant_message = None
        for message in messages.data:
            if message.role == "assistant":
                assistant_message = message
                break
        
        if not assistant_message:
            return {}
        
        # Extract content from the message
        content = ""
        for content_block in assistant_message.content:
            if content_block.type == "text":
                content += content_block.text.value
        
        # Debug: Print raw GPT response
        print(f"DEBUG: Raw GPT response: {content}")
        
        # Try to parse JSON from the response
        try:
            # Look for JSON in the response - handle both object and array formats
            start_idx = content.find('[')
            if start_idx == -1:
                start_idx = content.find('{')
            
            if start_idx != -1:
                # Find the matching closing bracket/brace
                if content[start_idx] == '[':
                    # Find matching closing bracket for array
                    bracket_count = 0
                    end_idx = start_idx
                    for i in range(start_idx, len(content)):
                        if content[i] == '[':
                            bracket_count += 1
                        elif content[i] == ']':
                            bracket_count -= 1
                            if bracket_count == 0:
                                end_idx = i + 1
                                break
                else:
                    # Find matching closing brace for object
                    brace_count = 0
                    end_idx = start_idx
                    for i in range(start_idx, len(content)):
                        if content[i] == '{':
                            brace_count += 1
                        elif content[i] == '}':
                            brace_count -= 1
                            if brace_count == 0:
                                end_idx = i + 1
                                break
                
                json_str = content[start_idx:end_idx]
                print(f"DEBUG: Extracted JSON string: {json_str}")
                structured_data = json.loads(json_str)
                
                # Handle the specific microservice format
                if "products" in structured_data and isinstance(structured_data["products"], list):
                    # Return the microservice format without company data
                    result = {
                        "products": structured_data["products"],
                        "Errors": structured_data.get("Errors", [])
                    }
                    print(f"DEBUG: Returning microservice format: {json.dumps(result, indent=2)}")
                    return result
                elif isinstance(structured_data, list):
                    # If structured_data is already a list, wrap it in microservice format
                    result = {
                        "products": [ensure_required_fields(product) for product in structured_data],
                        "Errors": []
                    }
                    print(f"DEBUG: Wrapped in microservice format: {json.dumps(result, indent=2)}")
                    return result
                else:
                    # Return single product in microservice format
                    result = {
                        "products": [ensure_required_fields(structured_data)],
                        "Errors": []
                    }
                    print(f"DEBUG: Single product in microservice format: {json.dumps(result, indent=2)}")
                    return result
            else:
                # If no JSON found, return empty structure
                print("DEBUG: No JSON found in GPT response")
                return {}
                
        except json.JSONDecodeError as e:
            # If JSON parsing fails, return empty structure
            print(f"DEBUG: JSON decode error: {e}")
            return {}
            
    except Exception as e:
        print(f"Error calling OpenAI Assistant API: {e}")
        return extract_structured_data_fallback(user_message, conversation_history)

def extract_structured_data_fallback(user_message: str, conversation_history: List[Dict[str, str]] = None) -> Dict[str, Any]:
    """Fallback method using chat completions if assistant is not available"""
    
    # Simple fallback - return empty structure if no assistant ID
    print("Warning: No OpenAI Assistant ID configured, cannot process request")
    return {}

def call_product_service(structured_data: Dict[str, Any]) -> Dict[str, Any]:
    """Call the existing product matching service"""
    try:
        # Extract products array from the microservice format
        if "products" in structured_data and isinstance(structured_data["products"], list):
            products_array = structured_data["products"]
        else:
            products_array = [structured_data]
        
        # Filter products to only include fields expected by ProductRequest model
        filtered_products = []
        for product in products_array:
            filtered_product = {
                "grade": product.get("grade"),
                "shape": product.get("shape"),
                "thickness": product.get("thickness"),
                "quantity": product.get("quantity"),
                "dimensions": product.get("dimensions", {}),
                "gauge": product.get("gauge"),
                "notes": product.get("notes"),
                "needs_clarification": product.get("needs_clarification", False),
                "clarification_prompt": product.get("clarification_prompt")
            }
            filtered_products.append(filtered_product)
        
        # Prepare the request payload for the service
        payload = filtered_products
        
        # Debug: Print what we're sending
        print(f"DEBUG: Sending payload to service: {json.dumps(payload, indent=2)}")
        
        # Make the request to the service
        response = requests.post(
            f"{SERVICE_URL}/match-products",
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=30
        )
        
        if response.status_code == 200:
            try:
                service_response = response.json()
                print(f"DEBUG: Service response: {json.dumps(service_response, indent=2)}")
                
                # Get original GPT products data
                original_products = structured_data.get("products", [])
                
                # Merge GPT data with service response and fetch complete product data
                merged_products = []
                for i, service_product in enumerate(service_response):
                    if i < len(original_products):
                        # Start with original GPT data
                        merged_product = original_products[i].copy()
                        
                        # Add service response data (match_pass, score, alternatives, etc.)
                        merged_product.update({
                            "internal_ref": service_product.get("internal_ref"),
                            "match_pass": service_product.get("match_pass"),
                            "score": service_product.get("score"),
                            "alternatives": service_product.get("alternatives", []),
                            "notes": service_product.get("notes"),
                            "clarification_prompt": service_product.get("clarification_prompt"),
                            "form": service_product.get("form")
                        })
                        
                        # If we have an internal reference, fetch complete product data
                        if service_product.get("internal_ref") and service_product.get("match_pass") in ["exact", "partial"]:
                            print(f"DEBUG: Fetching complete data for internal_ref: {service_product['internal_ref']}")
                            complete_product_data = fetch_product_by_internal_ref(service_product["internal_ref"])
                            
                            if complete_product_data and "error" not in complete_product_data:
                                # Only add catalog data that's missing or empty in original GPT data
                                for key, value in complete_product_data.items():
                                    if key not in merged_product or merged_product[key] in [None, "", "NO DATA", "No Data"]:
                                        merged_product[key] = value
                                print(f"DEBUG: Updated with complete catalog data: {json.dumps(complete_product_data, indent=2)}")
                            else:
                                print(f"DEBUG: Could not fetch complete data for {service_product['internal_ref']}")
                        
                        merged_products.append(merged_product)
                    else:
                        # If no original data, use service response as-is
                        merged_products.append(service_product)
                
                # Wrap the merged response in the microservice format (without company data)
                result = {
                    "products": merged_products,
                    "Errors": structured_data.get("Errors", [])
                }
                
                return result
            except Exception as e:
                print(f"DEBUG: Error parsing service response: {e}")
                return {"error": f"Failed to parse service response: {str(e)}"}
        else:
            # Debug: Print error response
            error_detail = response.text if response.text else "No error details"
            print(f"DEBUG: Service error response: {error_detail}")
            return {"error": f"Service returned status code {response.status_code}: {error_detail}"}
            
    except requests.exceptions.RequestException as e:
        return {"error": f"Failed to call service: {str(e)}"}

def generate_user_response(service_response: List[Dict[str, Any]], original_message: str) -> str:
    """Generate a natural language response for the user based on service results"""
    
    print(f"DEBUG: generate_user_response called with: {json.dumps(service_response, indent=2)}")
    
    if not service_response or len(service_response) == 0:
        return "I couldn't process your request. Please try providing more specific details about the product you're looking for."
    
    result = service_response[0]
    
    # Check if we got a match
    if result.get("match_pass") == "exact":
        internal_ref = result.get("internal_ref")
        grade = result.get("grade", "the specified grade")
        shape = result.get("shape", "product")
        
        response = f"Great! I found an exact match for your {shape.lower()} in {grade}. "
        response += f"The internal reference is: {internal_ref}"
        
        if result.get("notes"):
            response += f"\n\nNote: {result['notes']}"
            
    elif result.get("match_pass") == "partial":
        internal_ref = result.get("internal_ref")
        score = result.get("score", 0)
        notes = result.get("notes", "")
        
        response = f"I found a partial match (confidence: {score:.1%}). "
        response += f"The closest internal reference is: {internal_ref}"
        
        if notes:
            response += f"\n\nNote: {notes}"
            
        if result.get("alternatives"):
            response += "\n\nAlternative options:"
            for alt in result["alternatives"]:
                response += f"\n- {alt['internal_ref']}: {alt['reason']}"
                
    else:
        response = "I couldn't find a good match for your request. "
        
        if result.get("clarification_prompt"):
            response += f"\n\n{result['clarification_prompt']}"
        elif result.get("notes"):
            response += f"\n\n{result['notes']}"
        else:
            response += "Please try providing more specific details about the product specifications."
    
    return response

@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    """Main chat endpoint that processes natural language and returns results"""
    
    try:
        # Step 1: Extract structured data from natural language
        microservice_data = extract_structured_data(request.message, request.conversation_history)
        
        if not microservice_data or not microservice_data.get("products") or len(microservice_data["products"]) == 0:
            return ChatResponse(
                response="I'm having trouble understanding your request. Could you please provide more specific details about the product you're looking for?",
                structured_data=None,
                service_response=None
            )
        
        # Step 2: Call the product matching service
        service_response = call_product_service(microservice_data)
        
        if "error" in service_response:
            return ChatResponse(
                response=f"Sorry, I encountered an error while processing your request: {service_response['error']}",
                structured_data=structured_data,
                service_response=service_response
            )
        
        # Step 3: Generate natural language response
        if "error" in service_response:
            user_response = f"Sorry, I encountered an error while processing your request: {service_response['error']}"
        else:
            user_response = generate_user_response(service_response.get("products", []), request.message)
        
        return ChatResponse(
            response=user_response,
            structured_data=microservice_data["products"][0] if microservice_data and microservice_data.get("products") else None,
            service_response=service_response
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@app.post("/gpt-only", response_model=Dict[str, Any])
async def gpt_only_endpoint(request: ChatRequest):
    """Endpoint that returns only the GPT/Assistant response without calling the product service"""
    
    try:
        # Debug: Print the incoming request
        print(f"DEBUG: Received request - message: {request.message}")
        print(f"DEBUG: Received request - conversation_history: {request.conversation_history}")
        
        # Get only the structured data from GPT/Assistant (now returns microservice format)
        microservice_data = extract_structured_data(request.message, request.conversation_history)
        
        # Debug: Print what we got from GPT
        print(f"DEBUG: Microservice data from GPT: {json.dumps(microservice_data, indent=2)}")
        print(f"DEBUG: Type of microservice_data: {type(microservice_data)}")
        
        # Return the microservice format directly
        return microservice_data if microservice_data else {
            "products": [],
            "company": get_default_company_data(),
            "Errors": []
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "ChatGPT Product Matcher Assistant"}

@app.get("/openapi.yaml")
async def get_openapi_spec():
    """Serve the OpenAPI specification"""
    try:
        with open("openapi.yaml", "r") as f:
            content = f.read()
        return Response(content=content, media_type="application/x-yaml")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="OpenAPI specification not found")

@app.get("/")
async def root():
    """Root endpoint with links to documentation"""
    return {
        "message": "ChatGPT Product Matcher Assistant API",
        "version": "1.0.0",
        "endpoints": {
            "chat": "/chat",
            "health": "/health",
            "openapi_spec": "/openapi.yaml",
            "swagger_ui": "/docs",
            "redoc": "/redoc"
        },
        "documentation": {
            "swagger_ui": "http://localhost:8001/docs",
            "redoc": "http://localhost:8001/redoc",
            "openapi_assistant": "http://localhost:8001/openapi_assistant.html"
        }
    }

if __name__ == "__main__":
    uvicorn.run("chatgpt_wrapper:app", host="0.0.0.0", port=8001, reload=True) 