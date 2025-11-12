from typing import Dict, List, Any, Optional
import re
from data_layer import OlistDataLayer

class QueryTool:
    """Tool for executing validated SQL queries with safety guardrails"""
    
    def __init__(self, data_layer: OlistDataLayer):
        self.data_layer = data_layer
        self.max_rows = 1000
        self.allowed_operations = ['SELECT', 'WITH']
        self.blocked_keywords = ['DROP', 'DELETE', 'UPDATE', 'INSERT', 'ALTER', 'CREATE', 'TRUNCATE']
    
    def execute_query(self, query: str, limit: Optional[int] = None) -> Dict[str, Any]:
        """Execute SQL query with validation and safety checks"""
        
        # Validate query safety
        validation_result = self._validate_query_safety(query)
        if not validation_result['safe']:
            return {
                'success': False,
                'error': validation_result['error'],
                'data': [],
                'columns': [],
                'row_count': 0
            }
        
        # Apply row limit
        effective_limit = min(limit or self.max_rows, self.max_rows)
        # Inject LIMIT if missing
        if ' limit ' not in query.lower():
            query = f"{query.rstrip().rstrip(';')}\nLIMIT {effective_limit}"
        
        # Execute query
        result = self.data_layer.execute_query(query)
        
        if result['success']:
            # Add metadata
            result['query'] = query
            result['limited'] = result['row_count'] >= effective_limit
            result['preview'] = result['data'][:20]  # First 20 rows for preview
            
        return result
    
    def _validate_query_safety(self, query: str) -> Dict[str, Any]:
        """Validate that query is safe to execute"""
        query_upper = query.upper().strip()
        
        # Check for blocked keywords
        for keyword in self.blocked_keywords:
            if keyword in query_upper:
                return {
                    'safe': False,
                    'error': f'Query contains blocked keyword: {keyword}'
                }
        
        # Must start with allowed operation
        starts_with_allowed = any(query_upper.startswith(op) for op in self.allowed_operations)
        if not starts_with_allowed:
            return {
                'safe': False,
                'error': f'Query must start with one of: {", ".join(self.allowed_operations)}'
            }
        
        # Check for valid table names
        table_names = self._extract_table_names(query)
        invalid_tables = [t for t in table_names if t not in self.data_layer.tables]
        if invalid_tables:
            return {
                'safe': False,
                'error': f'Invalid table names: {", ".join(invalid_tables)}. Available tables: {", ".join(self.data_layer.tables.keys())}'
            }
        
        return {'safe': True, 'error': None}
    
    def _extract_table_names(self, query: str) -> List[str]:
        """Extract table names from SQL query"""
        # Simple regex to find table names after FROM and JOIN
        pattern = r'\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)'
        matches = re.findall(pattern, query, re.IGNORECASE)
        return list(set(matches))
    
    def build_aggregation_query(self, 
                              tables: List[str],
                              select_columns: List[str],
                              group_by: Optional[List[str]] = None,
                              where_conditions: Optional[List[str]] = None,
                              order_by: Optional[str] = None,
                              limit: Optional[int] = None) -> str:
        """Build a structured aggregation query"""
        
        # Start with main table
        main_table = tables[0]
        query_parts = [f"SELECT {', '.join(select_columns)}"]
        query_parts.append(f"FROM {main_table}")
        
        # Add joins for additional tables
        for table in tables[1:]:
            join_info = self._get_join_condition(main_table, table)
            if join_info:
                query_parts.append(f"LEFT JOIN {table} ON {join_info}")
        
        # Add WHERE conditions
        if where_conditions:
            query_parts.append(f"WHERE {' AND '.join(where_conditions)}")
        
        # Add GROUP BY
        if group_by:
            query_parts.append(f"GROUP BY {', '.join(group_by)}")
        
        # Add ORDER BY
        if order_by:
            query_parts.append(f"ORDER BY {order_by}")
        
        # Add LIMIT
        if limit:
            query_parts.append(f"LIMIT {limit}")
        
        return '\n'.join(query_parts)
    
    def _get_join_condition(self, table1: str, table2: str) -> Optional[str]:
        """Get JOIN condition between two tables"""
        join_conditions = {
            ('customers', 'orders'): 'customers.customer_id = orders.customer_id',
            ('orders', 'order_items'): 'orders.order_id = order_items.order_id',
            ('orders', 'payments'): 'orders.order_id = payments.order_id',
            ('orders', 'reviews'): 'orders.order_id = reviews.order_id',
            ('order_items', 'products'): 'order_items.product_id = products.product_id',
            ('order_items', 'sellers'): 'order_items.seller_id = sellers.seller_id',
            ('products', 'category_translation'): 'products.product_category_name = category_translation.product_category_name',
            ('customers', 'geolocation'): 'customers.customer_zip_code_prefix = geolocation.geolocation_zip_code_prefix',
            ('sellers', 'geolocation'): 'sellers.seller_zip_code_prefix = geolocation.geolocation_zip_code_prefix'
        }
        
        # Try both directions
        condition = join_conditions.get((table1, table2))
        if not condition:
            condition = join_conditions.get((table2, table1))
            if condition:
                # Swap table names in condition
                condition = condition.replace(table2, 'TEMP').replace(table1, table2).replace('TEMP', table1)
        
        return condition
    
    def get_aggregation_suggestions(self, intent: str) -> Dict[str, Any]:
        """Suggest aggregation queries based on user intent"""
        suggestions = {
            'revenue': {
                'query': """
                SELECT 
                    SUM(oi.price + oi.freight_value) as total_revenue,
                    COUNT(DISTINCT o.order_id) as order_count,
                    AVG(oi.price + oi.freight_value) as avg_order_value
                FROM orders o
                LEFT JOIN order_items oi ON o.order_id = oi.order_id
                WHERE o.order_status = 'delivered'
                """,
                'description': 'Total revenue, order count, and average order value'
            },
            'top_categories': {
                'query': """
                SELECT 
                    ct.product_category_name_english,
                    SUM(oi.price) as category_revenue,
                    COUNT(*) as item_count
                FROM order_items oi
                LEFT JOIN products p ON oi.product_id = p.product_id
                LEFT JOIN category_translation ct ON p.product_category_name = ct.product_category_name
                GROUP BY ct.product_category_name_english
                ORDER BY category_revenue DESC
                LIMIT 10
                """,
                'description': 'Top 10 product categories by revenue'
            },
            'state_analysis': {
                'query': """
                SELECT 
                    c.customer_state,
                    COUNT(DISTINCT o.order_id) as order_count,
                    SUM(oi.price + oi.freight_value) as total_spent,
                    AVG(oi.price + oi.freight_value) as avg_order_value
                FROM customers c
                LEFT JOIN orders o ON c.customer_id = o.customer_id
                LEFT JOIN order_items oi ON o.order_id = oi.order_id
                WHERE o.order_status = 'delivered'
                GROUP BY c.customer_state
                ORDER BY total_spent DESC
                """,
                'description': 'Sales analysis by customer state'
            },
            'monthly_trends': {
                'query': """
                SELECT 
                    DATE_TRUNC('month', o.order_purchase_timestamp::timestamp) as month,
                    COUNT(DISTINCT o.order_id) as orders,
                    SUM(oi.price + oi.freight_value) as revenue
                FROM orders o
                LEFT JOIN order_items oi ON o.order_id = oi.order_id
                WHERE o.order_status = 'delivered'
                GROUP BY DATE_TRUNC('month', o.order_purchase_timestamp::timestamp)
                ORDER BY month
                """,
                'description': 'Monthly order and revenue trends'
            }
        }
        
        # Find best match
        intent_lower = intent.lower()
        for key, suggestion in suggestions.items():
            if key in intent_lower or any(word in intent_lower for word in key.split('_')):
                return {
                    'success': True,
                    'suggestion': suggestion,
                    'query': suggestion['query'].strip()
                }
        
        return {
            'success': False,
            'error': 'No matching query suggestion found',
            'available_suggestions': list(suggestions.keys())
        }
    
    def explain_query(self, query: str) -> Dict[str, Any]:
        """Provide explanation of what a query does"""
        try:
            # Use DuckDB's EXPLAIN to get query plan
            explain_result = self.data_layer.conn.execute(f"EXPLAIN {query}").fetchall()
            
            # Extract table names and operations
            tables = self._extract_table_names(query)
            
            # Analyze query components
            query_upper = query.upper()
            operations = []
            
            if 'SELECT' in query_upper:
                operations.append('Data selection')
            if 'JOIN' in query_upper:
                operations.append('Table joining')
            if 'WHERE' in query_upper:
                operations.append('Filtering')
            if 'GROUP BY' in query_upper:
                operations.append('Grouping/Aggregation')
            if 'ORDER BY' in query_upper:
                operations.append('Sorting')
            if 'LIMIT' in query_upper:
                operations.append('Result limiting')
            
            return {
                'success': True,
                'tables_involved': tables,
                'operations': operations,
                'explanation': f"This query performs {', '.join(operations).lower()} on tables: {', '.join(tables)}",
                'query_plan': [row[0] for row in explain_result]
            }
        
        except Exception as e:
            return {
                'success': False,
                'error': f'Could not explain query: {str(e)}'
            }
