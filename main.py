from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import Optional
import os
import uuid
import logging
import json
from dotenv import load_dotenv

from data_layer import OlistDataLayer
from agent.orchestrator import OlistAgent
from test_logger import test_logger

# Load environment variables
load_dotenv()

# Configure detailed logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(title="Olist Agentic Data Chatbot", version="1.0.0")

# CORS for local frontend dev (Vite on 5173)
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Templates and static files
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")

# Global variables
data_layer = None
agent = None

class QueryRequest(BaseModel):
    query: str
    session_id: Optional[str] = None

class QueryResponse(BaseModel):
    success: bool
    response: dict
    session_id: str
    error: Optional[str] = None

@app.on_event("startup")
async def startup_event():
    """Initialize data layer and agent on startup"""
    global data_layer, agent
    
    try:
        # Log startup if testing
        test_logger.log_data_layer_operation("startup", {"event": "application_startup"})
        
        # Initialize data layer
        data_layer = OlistDataLayer("data")
        logger.info("Data layer initialized successfully")
        test_logger.log_data_layer_operation("initialization", {"status": "success", "tables_loaded": len(data_layer.tables)})
        
        # Get API key from environment
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            error_msg = "GEMINI_API_KEY environment variable not set"
            logger.error(error_msg)
            test_logger.log_error("configuration", error_msg)
            raise ValueError(error_msg)
        
        # Initialize agent
        agent = OlistAgent(data_layer, api_key)
        logger.info("Agent initialized successfully")
        test_logger.log_data_layer_operation("agent_initialization", {"status": "success"})
        
    except Exception as e:
        logger.error(f"Failed to initialize application: {e}")
        test_logger.log_error("startup", str(e))
        raise

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Serve the main chat interface"""
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/query", response_model=QueryResponse)
async def process_query(query_request: QueryRequest):
    """Process user query through the agent"""
    
    if not agent:
        raise HTTPException(status_code=500, detail="Agent not initialized")
    
    # Determine session id (client-provided or new)
    session_id = query_request.session_id or str(uuid.uuid4())
    
    try:
        logger.info(f"Processing query: '{query_request.query}' for session: {session_id}")
        
        # Log the incoming request
        test_logger.log_data_layer_operation("query_request", {
            "query": query_request.query,
            "session_id": session_id,
            "test_session": None
        })
        
        # Process query through agent
        result = agent.process_query(query_request.query, session_id)
        
        # Avoid JSON serialization errors for datetime/date objects in logs
        try:
            logger.info(f"Agent result: {json.dumps(result, indent=2, default=str)}")
        except Exception:
            logger.info(f"Agent result (non-JSON log): {str(result)}")
        
        # Log final response
        response_data = {
            "success": result['success'],
            "response": result['response'],
            "session_id": session_id
        }
        test_logger.log_final_response(response_data)
        
        return QueryResponse(**response_data)
        
    except Exception as e:
        logger.error(f"Error processing query: {e}")
        import traceback
        logger.error(f"Full traceback: {traceback.format_exc()}")
        
        # Log the error
        test_logger.log_error("query_processing", str(e), {
            "query": query_request.query,
            "session_id": session_id,
            "traceback": traceback.format_exc()
        })
        
        error_response = {
            "success": False,
            "response": {},
            "session_id": session_id,
            "error": str(e)
        }
        test_logger.log_final_response(error_response)
        
        return QueryResponse(**error_response)
    
    finally:
        # Agent manages test logging session lifecycle
        pass

@app.get("/schema")
async def get_schema():
    """Get database schema information"""
    
    if not data_layer:
        raise HTTPException(status_code=500, detail="Data layer not initialized")
    
    try:
        schema_info = data_layer.get_schema_info()
        return {"success": True, "schema": schema_info}
    
    except Exception as e:
        logger.error(f"Error getting schema: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    
    status = {
        "status": "healthy",
        "data_layer": data_layer is not None,
        "agent": agent is not None
    }
    
    if data_layer:
        status["tables_loaded"] = len(data_layer.tables)
    
    return status

@app.get("/session/{session_id}/history")
async def get_session_history(session_id: str):
    """Get session query history"""
    
    if not agent:
        raise HTTPException(status_code=500, detail="Agent not initialized")
    
    try:
        history = agent.memory_tool.get_recent_queries(session_id)
        return {"success": True, "history": history}
    
    except Exception as e:
        logger.error(f"Error getting session history: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/session/{session_id}")
async def clear_session(session_id: str):
    """Clear session data"""
    
    if not agent:
        raise HTTPException(status_code=500, detail="Agent not initialized")
    
    try:
        result = agent.memory_tool.clear_session(session_id)
        return result
    
    except Exception as e:
        logger.error(f"Error clearing session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    
    # Check for required environment variables
    if not os.getenv("GEMINI_API_KEY"):
        print("Error: GEMINI_API_KEY environment variable not set")
        print("Please set your Gemini API key:")
        print("export GEMINI_API_KEY='your-api-key-here'")
        exit(1)
    
    # Run the application
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
