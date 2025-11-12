"""Configuration settings for Olist chatbot"""

import os
from typing import Dict, List

class Config:
    """Application configuration"""
    
    # API Settings
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    
    # Data Settings
    DATA_DIR = "data"
    MAX_QUERY_ROWS = 1000
    MAX_CHART_POINTS = 500
    
    # Session Settings
    MAX_SESSION_HISTORY = 10
    SESSION_TIMEOUT_HOURS = 24
    
    # Security Settings
    ALLOWED_QUERY_TYPES = ["SELECT", "WITH"]
    BLOCKED_KEYWORDS = [
        "DROP", "DELETE", "UPDATE", "INSERT", "ALTER", 
        "CREATE", "TRUNCATE", "EXEC", "EXECUTE"
    ]
    
    # Rate Limiting
    MAX_QUERIES_PER_MINUTE = 30
    MAX_QUERIES_PER_HOUR = 200
    
    # Chart Settings
    CHART_WIDTH = 800
    CHART_HEIGHT = 600
    SUPPORTED_CHART_TYPES = ["line", "bar", "histogram", "pie", "scatter"]
    
    # Validation Settings
    MAX_QUERY_LENGTH = 2000
    MAX_TABLES_PER_QUERY = 5
    
    @classmethod
    def validate(cls) -> List[str]:
        """Validate configuration and return any errors"""
        errors = []
        
        if not cls.GEMINI_API_KEY:
            errors.append("GEMINI_API_KEY environment variable not set")
        
        if not os.path.exists(cls.DATA_DIR):
            errors.append(f"Data directory '{cls.DATA_DIR}' not found")
        
        return errors

class SecurityGuardrails:
    """Security and validation rules"""
    
    @staticmethod
    def validate_query_safety(query: str) -> Dict[str, any]:
        """Validate that a query is safe to execute"""
        
        query_upper = query.upper().strip()
        
        # Check length
        if len(query) > Config.MAX_QUERY_LENGTH:
            return {
                "safe": False,
                "error": f"Query too long (max {Config.MAX_QUERY_LENGTH} characters)"
            }
        
        # Check for blocked keywords
        for keyword in Config.BLOCKED_KEYWORDS:
            if keyword in query_upper:
                return {
                    "safe": False,
                    "error": f"Query contains blocked keyword: {keyword}"
                }
        
        # Must start with allowed operation
        starts_with_allowed = any(
            query_upper.startswith(op) for op in Config.ALLOWED_QUERY_TYPES
        )
        if not starts_with_allowed:
            return {
                "safe": False,
                "error": f"Query must start with: {', '.join(Config.ALLOWED_QUERY_TYPES)}"
            }
        
        # Check for suspicious patterns
        suspicious_patterns = [
            "UNION ALL SELECT",
            "INFORMATION_SCHEMA",
            "SYSTEM_USER",
            "@@VERSION",
            "LOAD_FILE",
            "INTO OUTFILE"
        ]
        
        for pattern in suspicious_patterns:
            if pattern in query_upper:
                return {
                    "safe": False,
                    "error": f"Query contains suspicious pattern: {pattern}"
                }
        
        return {"safe": True, "error": None}
    
    @staticmethod
    def sanitize_user_input(user_input: str) -> str:
        """Sanitize user input to prevent injection attacks"""
        
        # Remove potentially dangerous characters
        dangerous_chars = ["'", '"', ";", "--", "/*", "*/", "xp_", "sp_"]
        
        sanitized = user_input
        for char in dangerous_chars:
            sanitized = sanitized.replace(char, "")
        
        return sanitized.strip()
    
    @staticmethod
    def validate_table_access(table_names: List[str], allowed_tables: List[str]) -> Dict[str, any]:
        """Validate that requested tables are allowed"""
        
        invalid_tables = [t for t in table_names if t not in allowed_tables]
        
        if invalid_tables:
            return {
                "valid": False,
                "error": f"Access denied to tables: {', '.join(invalid_tables)}",
                "invalid_tables": invalid_tables
            }
        
        if len(table_names) > Config.MAX_TABLES_PER_QUERY:
            return {
                "valid": False,
                "error": f"Too many tables in query (max {Config.MAX_TABLES_PER_QUERY})"
            }
        
        return {"valid": True, "error": None}

class PerformanceGuardrails:
    """Performance monitoring and limits"""
    
    @staticmethod
    def validate_query_complexity(query: str) -> Dict[str, any]:
        """Validate query complexity to prevent resource exhaustion"""
        
        query_upper = query.upper()
        complexity_score = 0
        
        # Count JOINs
        join_count = query_upper.count("JOIN")
        complexity_score += join_count * 2
        
        # Count subqueries
        subquery_count = query_upper.count("SELECT") - 1  # Subtract main SELECT
        complexity_score += subquery_count * 3
        
        # Count aggregations
        agg_functions = ["SUM", "AVG", "COUNT", "MIN", "MAX", "GROUP BY"]
        for func in agg_functions:
            if func in query_upper:
                complexity_score += 1
        
        # Set complexity threshold
        max_complexity = 15
        
        if complexity_score > max_complexity:
            return {
                "valid": False,
                "error": f"Query too complex (score: {complexity_score}, max: {max_complexity})",
                "complexity_score": complexity_score
            }
        
        return {
            "valid": True,
            "complexity_score": complexity_score
        }
    
    @staticmethod
    def estimate_result_size(query: str, table_stats: Dict[str, int]) -> int:
        """Estimate the number of rows a query might return"""
        
        # Simple heuristic based on table sizes and operations
        query_upper = query.upper()
        
        # Find tables in query
        import re
        table_pattern = r'\bFROM\s+(\w+)|\bJOIN\s+(\w+)'
        matches = re.findall(table_pattern, query_upper)
        tables = [match[0] or match[1] for match in matches]
        
        if not tables:
            return 0
        
        # Estimate based on largest table
        max_rows = max(table_stats.get(table, 1000) for table in tables)
        
        # Reduce estimate based on filters
        if "WHERE" in query_upper:
            max_rows = max_rows // 10  # Assume filters reduce by 90%
        
        if "GROUP BY" in query_upper:
            max_rows = min(max_rows, 1000)  # Group by typically reduces rows
        
        if "LIMIT" in query_upper:
            # Extract LIMIT value
            limit_match = re.search(r'LIMIT\s+(\d+)', query_upper)
            if limit_match:
                limit_value = int(limit_match.group(1))
                max_rows = min(max_rows, limit_value)
        
        return max_rows
