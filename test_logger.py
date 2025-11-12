"""
Comprehensive Testing Logger for Olist Chatbot
Logs ALL intermediate results when TEST_FLAG is enabled
"""

import os
import json
import datetime
from typing import Dict, Any, Optional
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class TestLogger:
    """Comprehensive logger for all chatbot operations during testing"""
    
    def __init__(self):
        self.test_flag = os.getenv('TEST_FLAG', 'false').lower() == 'true'
        self.testing_dir = "testing"
        self.current_session = None
        self.log_file = None
        self.log_data = {}
        
        if self.test_flag:
            # Ensure testing directory exists
            os.makedirs(self.testing_dir, exist_ok=True)
    
    def start_session(self, user_query: str, session_id: str) -> Optional[str]:
        """Start a new testing session for a user query"""
        if not self.test_flag:
            return None
            
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        self.current_session = f"test_{timestamp}"
        self.log_file = os.path.join(self.testing_dir, f"{self.current_session}.json")
        
        self.log_data = {
            "session": {
                "id": session_id,
                "query": user_query,
                "start": datetime.datetime.now().isoformat(),
                "test_id": self.current_session
            },
            "steps": [],
            "llm": [],
            "queries": [],
            "tools": [],
            "errors": [],
            "result": None
        }
        
        self._write_log()
        return self.current_session
    
    def log_data_layer_operation(self, operation: str, details: Dict[str, Any]):
        """Log data layer operations (simplified)"""
        # Skip most data layer operations to reduce noise
        if operation in ["query_execution_start", "query_execution_success"]:
            return
        
        if not self.test_flag or not self.log_data:
            return
            
        # Only log important operations
        if operation in ["startup", "initialization", "agent_initialization"]:
            pass  # These are already captured in session info
    
    def log_tool_operation(self, tool_name: str, method: str, input_data: Any, output_data: Any):
        """Log tool operations (schema, query, chart, memory tools)"""
        if not self.test_flag or not self.log_data:
            return
        
        # Skip logging if output_data is None (avoid duplicates)
        if output_data is None:
            return
            
        # Compact tool logging
        tool_entry = {
            "tool": tool_name.replace('Tool', ''),  # Shorter name
            "method": method,
            "success": output_data.get('success', False) if isinstance(output_data, dict) else True,
            "time": datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }
        
        # Add full output data
        if isinstance(output_data, dict):
            tool_entry["output"] = self._serialize_data(output_data)
        else:
            tool_entry["output"] = self._serialize_data(output_data)
            
        self.log_data["tools"].append(tool_entry)
        self._write_log()
    
    def log_llm_interaction(self, prompt: str, response: str, model: str = "gemini"):
        """Log LLM interactions (prompts sent and responses received)"""
        if not self.test_flag or not self.log_data:
            return
        
        # Only log if response is provided (avoid duplicate entries)
        if not response:
            return
            
        # Compact LLM logging
        llm_entry = {
            "model": model.split('/')[-1] if '/' in model else model,  # Short model name
            "prompt_chars": len(prompt),
            "response_chars": len(response),
            "time": datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }
        
        # Extract key info from prompt and response
        if "intent" in prompt.lower() or "analyze" in prompt.lower():
            llm_entry["type"] = "interpret"
        elif "plan" in prompt.lower():
            llm_entry["type"] = "plan"
        else:
            llm_entry["type"] = "other"
            
        # Store full prompts and responses for debugging
        llm_entry["prompt"] = prompt
        llm_entry["response"] = response
            
        self.log_data["llm"].append(llm_entry)
        self._write_log()
    
    def log_agent_step(self, step_type: str, step_number: int, input_context: Dict, output_result: Dict):
        """Log agent orchestrator steps (interpret, plan, validate, execute, verify, respond)"""
        if not self.test_flag or not self.log_data:
            return
            
        # Compact step logging - only essential info
        step_entry = {
            "step": step_type,
            "num": step_number,
            "success": output_result.get('success', False),
            "time": datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }
        
        # Add full results based on step type
        if step_type == "interpret" and output_result.get('interpretation'):
            step_entry["interpretation"] = output_result['interpretation']
            
        elif step_type == "plan" and output_result.get('plan'):
            step_entry["plan"] = output_result['plan']
            
        elif step_type == "validate" and output_result.get('validation_results'):
            step_entry["validation"] = output_result['validation_results']
            
        elif step_type == "execute" and output_result.get('execution_results'):
            step_entry["execution_results"] = output_result['execution_results']
            
        elif step_type == "verify" and output_result.get('verification'):
            step_entry["verification"] = output_result['verification']
            
        elif step_type == "respond" and output_result.get('response'):
            step_entry["response"] = output_result['response']
        
        # Add error if present
        if output_result.get('error'):
            step_entry["error"] = output_result['error']
            
        self.log_data["steps"].append(step_entry)
        self._write_log()
    
    def log_memory_operation(self, operation: str, session_id: str, data: Any):
        """Log memory tool operations (context updates, history storage)"""
        if not self.test_flag:
            return
            
        log_entry = {
            "timestamp": datetime.datetime.now().isoformat(),
            "operation": operation,
            "session_id": session_id,
            "data": self._serialize_data(data)
        }
        self.log_data["memory_operations"].append(log_entry)
        self._write_log()
    
    def log_query_execution(self, sql_query: str, result: Dict[str, Any], execution_time: float = None):
        """Log SQL query executions"""
        if not self.test_flag or not self.log_data:
            return
            
        # Compact query logging
        query_entry = {
            "sql": sql_query.strip(),
            "success": result.get('success', False),
            "rows": result.get('row_count', 0),
            "cols": len(result.get('columns', [])),
            "time": datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }
        
        # Add error if query failed
        if not result.get('success') and result.get('error'):
            query_entry["error"] = result['error']
            
        # Add full query results
        if result.get('success'):
            query_entry["data"] = result.get('data', [])
            query_entry["columns"] = result.get('columns', [])
            
        self.log_data["queries"].append(query_entry)
        self._write_log()
    
    def log_chart_generation(self, chart_type: str, data: Any, result: Dict[str, Any]):
        """Log chart generation operations (simplified)"""
        if not self.test_flag or not self.log_data:
            return
            
        # Compact chart logging
        chart_entry = {
            "type": chart_type,
            "success": result.get('success', False),
            "time": datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }
        
        if result.get('error'):
            chart_entry["error"] = result['error']
            
        # Add to tools array instead of separate section
        self.log_data["tools"].append(chart_entry)
        self._write_log()
    
    def log_error(self, error_type: str, error_message: str, context: Dict[str, Any] = None):
        """Log errors that occur during processing"""
        if not self.test_flag or not self.log_data:
            return
            
        # Compact error logging
        error_entry = {
            "type": error_type,
            "message": error_message,
            "time": datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }
        
        self.log_data["errors"].append(error_entry)
        self._write_log()
    
    def log_final_response(self, response: Dict[str, Any]):
        """Log the final response sent to user"""
        if not self.test_flag or not self.log_data:
            return
            
        # Full final response
        final_result = {
            "success": response.get('success', False),
            "full_response": self._serialize_data(response),
            "time": datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        }
            
        self.log_data["result"] = final_result
        self._write_log()
    
    def end_session(self):
        """End the current testing session"""
        if not self.test_flag or not self.current_session:
            return
            
        # Add session end info
        self.log_data["session"]["end"] = datetime.datetime.now().isoformat()
        self.log_data["session"]["duration"] = (
            datetime.datetime.fromisoformat(self.log_data["session"]["end"]) -
            datetime.datetime.fromisoformat(self.log_data["session"]["start"])
        ).total_seconds()
        
        # Compact summary
        self.log_data["summary"] = {
            "steps": len(self.log_data["steps"]),
            "llm_calls": len(self.log_data["llm"]),
            "queries": len(self.log_data["queries"]),
            "tools": len(self.log_data["tools"]),
            "errors": len(self.log_data["errors"]),
            "success": len(self.log_data["errors"]) == 0
        }
        
        self._write_log()
        
        print(f"🧪 TEST LOG: {self.log_file}")
        print(f"📊 Summary: {self.log_data['summary']['steps']} steps, "
              f"{self.log_data['summary']['queries']} queries, "
              f"{self.log_data['summary']['errors']} errors")
    
    def _serialize_data(self, data: Any) -> Any:
        """Serialize data for JSON storage"""
        try:
            if isinstance(data, (dict, list, str, int, float, bool)) or data is None:
                return data
            else:
                return str(data)
        except Exception:
            return f"<non-serializable: {type(data).__name__}>"
    
    def _write_log(self):
        """Write current log data to file"""
        if not self.test_flag or not self.log_file:
            return
            
        try:
            with open(self.log_file, 'w', encoding='utf-8') as f:
                json.dump(self.log_data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"❌ Failed to write test log: {e}")

# Global test logger instance
test_logger = TestLogger()
