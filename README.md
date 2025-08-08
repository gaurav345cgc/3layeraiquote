# 3-Layer Backend with ChatGPT Assistant

This project consists of a product matching service with a ChatGPT assistant wrapper that allows users to interact with the system using natural language.

## Project Structure

- `service.py` - The original product matching service (FastAPI)
- `chatgpt_wrapper.py` - ChatGPT assistant wrapper that processes natural language
- `product.xlsx` - Product catalog database
- `req.txt` - Python dependencies
- `test_chatgpt_wrapper.py` - Test script for the ChatGPT wrapper
- `example` - Example curl commands for the original service
- `openapi.yaml` - OpenAPI specification for the ChatGPT wrapper
- `openapi_assistant.html` - Interactive OpenAPI assistant interface
- `serve_openapi.py` - Simple HTTP server to serve the OpenAPI assistant

## Architecture

```
User Input (Natural Language)
           ↓
   ChatGPT Assistant (Port 8001)
           ↓
   Structured Data Extraction
           ↓
   Product Matching Service (Port 8000)
           ↓
   Product Catalog (product.xlsx)
           ↓
   Structured Response
           ↓
   Natural Language Response
```

## Setup Instructions

### 1. Install Dependencies

```bash
pip install -r req.txt
```

### 2. Set Environment Variables

```bash
# Required for OpenAI functionality
export OPENAI_API_KEY="your-openai-api-key-here"

# Required for OpenAI Assistant (configured on OpenAI platform)
export OPENAI_ASSISTANT_ID="your-assistant-id-here"

# Optional: Configure service URLs
export SERVICE_URL="http://localhost:8000"
export SMARTQUOTE_CATALOG="product.xlsx"
```

### 3. Start the Services

**Terminal 1 - Start the original product matching service:**
```bash
python service.py
```
This will start the service on `http://localhost:8000`

**Terminal 2 - Start the ChatGPT wrapper:**
```bash
python chatgpt_wrapper.py
```
This will start the wrapper on `http://localhost:8001`

## Usage

### Using the ChatGPT Assistant (Recommended)

The ChatGPT assistant accepts natural language input and converts it to structured data for the product matching service.

**Endpoint:** `POST http://localhost:8001/chat`

**Example Request:**
```json
{
  "message": "I need a 316/316L round bar with 0.25 inch diameter, 12 feet long",
  "conversation_history": []
}
```

**Example Response:**
```json
{
  "response": "Great! I found an exact match for your round bar in 316/316L. The internal reference is: R3162500",
  "structured_data": {
    "grade": "316/316L",
    "shape": "ROUND_BAR",
    "dimensions": {
      "outer_diameter": 0.25
    },
    "notes": "12 feet long"
  },
  "service_response": [
    {
      "grade": "316/316L",
      "shape": "ROUND_BAR",
      "internal_ref": "R3162500",
      "match_pass": "exact",
      "score": 1.0
    }
  ]
}
```

### Using the Original Service Directly

**Endpoint:** `POST http://localhost:8000/match-products`

**Example Request:**
```json
[{
  "grade": "316/316L",
  "shape": "ROUND_BAR",
  "thickness": null,
  "quantity": 1,
  "dimensions": {"outer_diameter": 0.25, "length": 144},
  "gauge": null,
  "notes": "Domestic MFG"
}]
```

## Supported Product Types

The system supports the following product shapes:

1. **PLATE** - Flat sheets with thickness and dimensions
2. **ROUND_BAR** - Cylindrical bars with diameter
3. **RECTANGULAR_BAR** - Bars with rectangular cross-section
4. **PIPE** - Hollow cylindrical products
5. **TUBING** - Hollow tubes with inner/outer diameters

## Common Grades

The system recognizes various stainless steel grades including:
- 316, 316L, 304, 303, 317, 317L
- 321, 347, 410, 420, 440
- 17-4, 15-5, 13-8
- 2205, 2507, 254SMO
- 904L, 6MO, C276, C22, C2000
- And many more...

## Testing

Run the test script to see examples of both services in action:

```bash
python test_chatgpt_wrapper.py
```

This will test various natural language inputs and show how they're processed by the ChatGPT assistant.

## API Documentation

Once the services are running, you can access the interactive API documentation:

- **Original Service:** http://localhost:8000/docs
- **ChatGPT Wrapper:** http://localhost:8001/docs
- **OpenAPI Assistant Interface:** http://localhost:8080/openapi_assistant.html

### OpenAPI Assistant

The OpenAPI assistant provides an interactive interface for testing the API:

1. **Start the OpenAPI assistant server:**
   ```bash
   python serve_openapi.py
   ```

2. **Open your browser to:** http://localhost:8080/openapi_assistant.html

3. **Features:**
   - Quick test buttons for common scenarios
   - Interactive Swagger UI documentation
   - Real-time API testing
   - Configurable API endpoint URL
   - Response visualization

The assistant includes:
- **Quick Test Interface:** One-click testing of common product queries
- **Swagger UI:** Full interactive API documentation
- **Response Viewer:** Formatted JSON responses with syntax highlighting
- **Error Handling:** Clear error messages and status indicators

## Natural Language Examples

Here are some example natural language inputs that work with the ChatGPT assistant:

1. **Round Bar:** "I need a 316/316L round bar with 0.25 inch diameter, 12 feet long"
2. **Plate:** "Looking for 316 stainless steel plate, 0.75 inches thick, 4x8 feet"
3. **Tubing:** "Need 303 stainless tubing with 0.5 inch outer diameter and 0.25 inch inner diameter"
4. **Gauge Plate:** "I want 11 gauge 304 stainless steel plate"
5. **Rectangular Bar:** "Looking for 316 rectangular bar, 1.5 x 2 inches"

## Error Handling

The system provides helpful error messages and clarification prompts when:

- Product specifications are incomplete
- No matching products are found
- Multiple possible matches exist
- Invalid dimensions are provided

## Health Checks

Both services provide health check endpoints:

- **Original Service:** `GET http://localhost:8000/health`
- **ChatGPT Wrapper:** `GET http://localhost:8001/health` 