import google.generativeai as genai
from typing import Dict, Any, List, Optional
import json
from enum import Enum
import re

from tools.schema_tool import SchemaTool
from tools.query_tool import QueryTool
from tools.chart_tool import ChartTool
from tools.memory_tool import MemoryTool
from test_logger import test_logger

class AgentStep(Enum):
    INTERPRET = "interpret"
    PLAN = "plan"
    VALIDATE = "validate"
    EXECUTE = "execute"
    VERIFY = "verify"
    RESPOND = "respond"

class OlistAgent:
    """ReAct-style orchestrator agent for Olist data queries"""
    
    def __init__(self, data_layer, api_key: str):
        # Initialize tools
        self.schema_tool = SchemaTool(data_layer)
        self.query_tool = QueryTool(data_layer)
        self.chart_tool = ChartTool()
        self.memory_tool = MemoryTool()
        
        # Initialize Gemini
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('models/gemini-2.5-flash')
        
        self.max_steps = 4
        self.current_session = None
    
    def process_query(self, user_query: str, session_id: str) -> Dict[str, Any]:
        """Main entry point for processing user queries"""
        
        self.current_session = session_id
        
        # Start test logging session
        test_logger.start_session(user_query, session_id)
        
        try:
            # Create session if it doesn't exist
            self.memory_tool.create_session(session_id)
            
            # Process through ReAct loop
            result = self._react_loop(user_query, session_id)
            
            # Log final result
            test_logger.log_final_response(result)
            
            return result
            
        except Exception as e:
            # Log any errors
            test_logger.log_error("agent_processing", str(e))
            raise
        finally:
            # End test logging session
            test_logger.end_session()
    
    def _react_loop(self, user_query: str, session_id: str) -> Dict[str, Any]:
        """ReAct loop: Reason and Act iteratively"""
        
        steps_taken = []
        context = {
            'user_query': user_query,
            'session_id': session_id,
            'steps': steps_taken
        }
        
        for step_num in range(self.max_steps):
            # Determine next step
            if step_num == 0:
                step_type = AgentStep.INTERPRET
            else:
                step_type = self._determine_next_step(context)
            
            # Execute step
            step_result = self._execute_step(step_type, context)
            steps_taken.append({
                'step_number': step_num + 1,
                'step_type': step_type.value,
                'result': step_result
            })
            
            # Check if we're done
            if step_type == AgentStep.RESPOND:
                break
            
            # For interpretation step, only break if clarification is needed
            if step_type == AgentStep.INTERPRET and step_result.get('interpretation', {}).get('needs_clarification', False):
                break
            
            # Update context
            context['steps'] = steps_taken
        
        # Generate final response
        final_response = self._generate_final_response(context)
        
        return {
            'success': True,
            'response': final_response,
            'steps_taken': len(steps_taken),
            'execution_trace': steps_taken
        }
    
    def _determine_next_step(self, context: Dict[str, Any]) -> AgentStep:
        """Determine the next step based on current context"""
        
        last_step = context['steps'][-1] if context['steps'] else None
        
        if not last_step:
            return AgentStep.INTERPRET
        
        last_step_type = last_step['step_type']
        last_result = last_step['result']
        
        # Step progression logic
        if last_step_type == 'interpret':
            needs = last_result.get('interpretation', {}).get('needs_clarification', False)
            return AgentStep.RESPOND if needs else AgentStep.PLAN
        
        elif last_step_type == 'plan':
            return AgentStep.VALIDATE
        
        elif last_step_type == 'validate':
            if last_result.get('valid'):
                return AgentStep.EXECUTE
            else:
                return AgentStep.PLAN  # Re-plan if validation failed
        
        elif last_step_type == 'execute':
            return AgentStep.VERIFY
        
        elif last_step_type == 'verify':
            if last_result.get('needs_chart'):
                return AgentStep.EXECUTE  # Execute chart creation
            else:
                return AgentStep.RESPOND
        
        return AgentStep.RESPOND
    
    def _execute_step(self, step_type: AgentStep, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a single agent step"""
        
        if step_type == AgentStep.INTERPRET:
            result = self._interpret_query(context)
        elif step_type == AgentStep.PLAN:
            result = self._plan_execution(context)
        elif step_type == AgentStep.VALIDATE:
            result = self._validate_plan(context)
        elif step_type == AgentStep.EXECUTE:
            result = self._execute_plan(context)
        elif step_type == AgentStep.VERIFY:
            result = self._verify_results(context)
        elif step_type == AgentStep.RESPOND:
            result = self._prepare_response(context)
        else:
            result = {'error': f'Unknown step type: {step_type}'}
        
        # Log the completed step with result (only once)
        test_logger.log_agent_step(step_type.value, len(context.get('steps', [])) + 1, context, result)
        
        return result
    
    def _interpret_query(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Interpret user query and extract intent"""
        
        user_query = context['user_query']
        session_id = context['session_id']
        
        # Get session context
        session_context = self.memory_tool.get_context_suggestions(session_id, user_query)
        
        # Create interpretation prompt (include session context hints)
        context_hint = ""
        if session_context.get('success'):
            suggestions = session_context.get('suggestions', [])
            ctx = []
            for s in suggestions:
                if s.get('type') in ('table_reuse','filter_reuse','chart_suggestion','column_suggestion'):
                    ctx.append(s.get('suggestion'))
            if ctx:
                context_hint = "\\nSession context: " + " | ".join(ctx)

        prompt = f"""You are a data analyst. Analyze this query and respond with ONLY valid JSON, no other text.

Query: "{user_query}"

Available tables: customers, orders, order_items, products, sellers, payments, reviews, geolocation, category_translation
{context_hint}

Analyze the query and determine:
- If asking about "revenue" or "sales" → intent: "revenue_analysis"
- If asking about "categories" or "products" → intent: "category_analysis" 
- If asking about "trends" or "monthly" → intent: "trend_analysis"
- If asking for "chart" or "visualization" → chart_requested: true
- If asking about "delivery time", "delays", or "shipping" → intent: "delivery_performance"
- If asking about "reviews", "ratings", or "satisfaction" → intent: "review_distribution"
- If asking for "top sellers" or "best sellers" → intent: "top_sellers"
- If asking for "top products" or "best products" → intent: "top_products"
- If asking for "order status" or "status breakdown" → intent: "order_status_breakdown"
- If asking about "repeat customers", "retention", or "loyal customers" → intent: "repeat_customers"

Return this exact JSON structure:
{{
    "intent": "revenue_analysis",
    "tables_needed": ["customers", "orders", "order_items"],
    "columns": ["customer_state", "total_revenue"],
    "filters": ["order_status = 'delivered'"],
    "aggregation": "sum",
    "chart_requested": false,
    "chart_type": "bar",
    "needs_clarification": false,
    "clarification_question": ""
}}"""
        
        try:
            # Log LLM interaction
            test_logger.log_llm_interaction(prompt, "", "gemini-2.5-flash")
            
            response = self.model.generate_content(prompt)
            response_text = response.text.strip()
            
            # Log LLM response
            test_logger.log_llm_interaction(prompt, response_text, "gemini-2.5-flash")
            
            # Clean up the response to extract JSON robustly
            fence = re.search(r'```json(.*?)```', response_text, re.S | re.I)
            raw = fence.group(1).strip() if fence else response_text
            brace = re.search(r'\{[\s\S]*\}', raw)
            if brace:
                raw = brace.group(0)
            interpretation = json.loads(raw)
            
            return {
                'success': True,
                'interpretation': interpretation,
                'complete': not interpretation.get('needs_clarification', False)
            }
        
        except Exception as e:
            return {
                'success': False,
                'error': f'Failed to interpret query: {str(e)}',
                'complete': True
            }
    
    def _plan_execution(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Plan the execution steps"""
        
        interpretation = None
        for step in context['steps']:
            if step['step_type'] == 'interpret' and step['result'].get('interpretation'):
                interpretation = step['result']['interpretation']
                break
        
        if not interpretation:
            return {'success': False, 'error': 'No interpretation available'}
        
        # Create execution plan
        plan = {
            'steps': [],
            'query_needed': True,
            'chart_needed': interpretation.get('chart_requested', False)
        }
        
        # Step 1: Build SQL query
        if interpretation.get('tables_needed'):
            tables = interpretation['tables_needed']
            columns = interpretation.get('columns', [])
            filters = interpretation.get('filters', [])
            aggregation = interpretation.get('aggregation')
            
            plan['steps'].append({
                'type': 'sql_query',
                'tables': tables,
                'columns': columns,
                'filters': filters,
                'aggregation': aggregation
            })
        
        # Step 2: Create chart if requested
        if plan['chart_needed']:
            plan['steps'].append({
                'type': 'create_chart',
                'chart_type': interpretation.get('chart_type', 'bar')
            })
        
        return {
            'success': True,
            'plan': plan,
            'complete': False
        }
    
    def _validate_plan(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Validate the execution plan"""
        
        plan = None
        for step in context['steps']:
            if step['step_type'] == 'plan' and step['result'].get('plan'):
                plan = step['result']['plan']
                break
        
        if not plan:
            return {'success': False, 'error': 'No plan available'}
        
        validation_results = []
        
        for step in plan['steps']:
            if step['type'] == 'sql_query':
                # Validate tables exist
                tables = step.get('tables', [])
                available_tables = self.schema_tool.get_available_tables()
                
                invalid_tables = [t for t in tables if t not in available_tables]
                if invalid_tables:
                    validation_results.append({
                        'valid': False,
                        'error': f'Invalid tables: {invalid_tables}'
                    })
                else:
                    validation_results.append({'valid': True})
        
        overall_valid = all(result.get('valid', False) for result in validation_results)
        
        return {
            'success': True,
            'valid': overall_valid,
            'validation_results': validation_results,
            'complete': False
        }
    
    def _execute_plan(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the planned steps"""
        
        plan = None
        for step in context['steps']:
            if step['step_type'] == 'plan' and step['result'].get('plan'):
                plan = step['result']['plan']
                break
        
        if not plan:
            return {'success': False, 'error': 'No plan available'}
        
        execution_results = []
        query_result = None
        
        for step in plan['steps']:
            if step['type'] == 'sql_query':
                # Build and execute SQL query
                query = self._build_sql_query(step, context)
                if query:
                    # Log query execution
                    test_logger.log_tool_operation("QueryTool", "execute_query", query, None)
                    
                    result = self.query_tool.execute_query(query)
                    
                    # Log query result
                    test_logger.log_query_execution(query, result)
                    test_logger.log_tool_operation("QueryTool", "execute_query", query, result)
                    
                    # Update memory with query info
                    if result.get('success'):
                        self.memory_tool.add_query_to_history(context['session_id'], {
                            'query_type': 'sql',
                            'tables_used': step.get('tables', []),
                            'filters': step.get('filters', []),
                            'group_by': None,
                            'columns_used': step.get('columns', []),
                            'chart_created': False
                        })
                    
                    execution_results.append({
                        'type': 'query',
                        'query': query,
                        'result': result
                    })
                    query_result = result
            
            elif step['type'] == 'create_chart' and query_result and query_result.get('success'):
                # Create chart from query results
                chart_result = self.chart_tool.create_chart(
                    data=query_result['data'],
                    columns=query_result['columns'],
                    chart_type=step.get('chart_type', 'bar')
                )
                # Update memory with chart info
                self.memory_tool.add_query_to_history(context['session_id'], {
                    'query_type': 'chart',
                    'tables_used': [],
                    'columns_used': query_result.get('columns', []),
                    'chart_created': chart_result.get('success', False),
                    'chart_type': step.get('chart_type', 'bar')
                })
                execution_results.append({
                    'type': 'chart',
                    'result': chart_result
                })
        
        return {
            'success': True,
            'execution_results': execution_results,
            'complete': False
        }
    
    def _build_sql_query(self, step: Dict[str, Any], context: Dict[str, Any]) -> Optional[str]:
        """Build SQL query from step specification"""
        
        tables = step.get('tables', [])
        columns = step.get('columns', [])
        filters = step.get('filters', [])
        aggregation = step.get('aggregation')
        
        if not tables:
            return None
        
        # Get interpretation from context
        interpretation = None
        for context_step in context.get('steps', []):
            if context_step.get('step_type') == 'interpret':
                interpretation = context_step.get('result', {}).get('interpretation', {})
                break
        
        if interpretation:
            intent = interpretation.get('intent', '')
            user_query = context.get('user_query', '').lower()
            constraints = self._extract_constraints(user_query)
            
            # Debug: print(f"🔍 Intent: {intent}, User Query: {user_query}")
            
            # Build query based on intent and user query content
            if 'total' in user_query and 'order' in user_query:
                return "SELECT COUNT(*) as total_orders FROM orders"
            elif 'seller' in user_query and ('satisfaction' in user_query or 'delivery' in user_query):
                return self._build_seller_performance_query(user_query)
            elif 'payment' in user_query and ('trend' in user_query or 'method' in user_query):
                return self._build_payment_analysis_query(user_query)
            elif 'profit' in user_query or 'margin' in user_query:
                return self._build_profit_analysis_query(user_query)
            elif 'customer' in user_query and ('pattern' in user_query or 'behavior' in user_query):
                return self._build_customer_behavior_query(user_query)
            elif 'dashboard' in user_query or 'comprehensive' in user_query:
                return self._build_comprehensive_analysis_query(user_query)
            # Prioritize specific "top sellers/products" ahead of generic review distribution
            elif intent == 'top_sellers' or (('top' in user_query or 'best' in user_query) and 'seller' in user_query):
                return self._build_top_sellers_query(top_n=constraints.get('top_n', 20), min_orders=constraints.get('min_orders', 0))
            elif intent == 'top_products' or (('top' in user_query or 'best' in user_query) and 'product' in user_query):
                return self._build_top_products_query(top_n=constraints.get('top_n', 20))
            elif intent == 'category_analysis' or 'categor' in user_query:
                return self._build_category_query(tables, filters, top_n=constraints.get('top_n', 10))
            elif intent == 'trend_analysis' or 'trend' in user_query or 'monthly' in user_query:
                return self._build_trend_query(tables, filters, months=constraints.get('months', 24))
            elif intent == 'revenue_analysis' or 'revenue' in user_query or 'state' in user_query:
                return self._build_revenue_query(tables, filters, top_n=constraints.get('top_n', 20))
            elif intent == 'delivery_performance' or 'delivery' in user_query or 'shipping' in user_query:
                return self._build_delivery_performance_query()
            elif intent == 'review_distribution' or (('review' in user_query or 'rating' in user_query) and 'seller' not in user_query):
                return self._build_review_distribution_query()
            elif intent == 'order_status_breakdown' or ('status' in user_query and 'order' in user_query):
                return self._build_order_status_breakdown_query()
            elif intent == 'repeat_customers' or ('repeat' in user_query and 'customer' in user_query) or 'retention' in user_query:
                return self._build_repeat_customers_query()
        
        # Fallback to simple query
        if aggregation and aggregation.lower() == 'count':
            return f"SELECT COUNT(*) as total_count FROM {tables[0]} LIMIT 100"
        
        select_cols = columns if columns and columns != ['*'] else ['*']
        query_parts = [f"SELECT {', '.join(select_cols)}"]
        query_parts.append(f"FROM {tables[0]}")
        
        # Add joins for additional tables
        for table in tables[1:]:
            join_condition = self.query_tool._get_join_condition(tables[0], table)
            if join_condition:
                query_parts.append(f"LEFT JOIN {table} ON {join_condition}")
        
        # Add filters
        if filters:
            query_parts.append(f"WHERE {' AND '.join(filters)}")
        
        query_parts.append("LIMIT 100")
        return '\n'.join(query_parts)
    
    def _extract_constraints(self, user_query: str) -> Dict[str, int]:
        """Extract 'top N', 'at least N orders', and 'last N months' constraints from text."""
        constraints = {'top_n': 0, 'min_orders': 0, 'months': 0}
        try:
            m = re.search(r'\btop\s+(\d+)', user_query)
            if m:
                constraints['top_n'] = int(m.group(1))
            m = re.search(r'\bat\s+least\s+(\d+)\s+orders', user_query)
            if m:
                constraints['min_orders'] = int(m.group(1))
            m = re.search(r'\b(last|past)\s+(\d+)\s+months?', user_query)
            if m:
                constraints['months'] = int(m.group(2))
        except Exception:
            pass
        return constraints
    
    def _build_revenue_query(self, tables, filters, top_n: int = 20):
        """Build revenue analysis query"""
        limit_val = top_n or 20
        return f"""
        SELECT 
            c.customer_state,
            SUM(oi.price + oi.freight_value) as total_revenue,
            COUNT(DISTINCT o.order_id) as order_count,
            AVG(oi.price + oi.freight_value) as avg_order_value
        FROM customers c
        LEFT JOIN orders o ON c.customer_id = o.customer_id
        LEFT JOIN order_items oi ON o.order_id = oi.order_id
        WHERE o.order_status = 'delivered'
        GROUP BY c.customer_state
        ORDER BY total_revenue DESC
        LIMIT {limit_val}
        """
    
    def _build_delivery_performance_query(self):
        """Average delivery days and delay vs estimate by state"""
        return """
        SELECT
            c.customer_state,
            AVG(date_diff('day',
                CAST(o.order_purchase_timestamp AS DATE),
                CAST(o.order_delivered_customer_date AS DATE))) AS avg_delivery_days,
            AVG(date_diff('day',
                CAST(o.order_estimated_delivery_date AS DATE),
                CAST(o.order_delivered_customer_date AS DATE))) AS avg_days_vs_estimate,
            COUNT(DISTINCT o.order_id) AS orders
        FROM customers c
        LEFT JOIN orders o ON c.customer_id = o.customer_id
        WHERE o.order_status = 'delivered'
          AND o.order_delivered_customer_date IS NOT NULL
          AND o.order_estimated_delivery_date IS NOT NULL
        GROUP BY c.customer_state
        HAVING COUNT(DISTINCT o.order_id) >= 50
        ORDER BY avg_delivery_days
        LIMIT 27
        """
    
    def _build_review_distribution_query(self):
        """Distribution of review scores"""
        return """
        SELECT 
            r.review_score,
            COUNT(*) AS review_count,
            AVG(p.payment_value) AS avg_payment_value
        FROM reviews r
        LEFT JOIN orders o ON r.order_id = o.order_id
        LEFT JOIN payments p ON o.order_id = p.order_id
        GROUP BY r.review_score
        ORDER BY r.review_score
        LIMIT 10
        """
    
    def _build_top_sellers_query(self, top_n: int = 20, min_orders: int = 0):
        """Top sellers by revenue and orders"""
        limit_val = top_n or 20
        min_orders_val = min_orders or 0
        return f"""
        SELECT
            s.seller_id,
            s.seller_city,
            s.seller_state,
            COUNT(DISTINCT o.order_id) AS orders,
            SUM(oi.price + oi.freight_value) AS revenue,
            AVG(r.review_score) AS avg_review
        FROM sellers s
        LEFT JOIN order_items oi ON s.seller_id = oi.seller_id
        LEFT JOIN orders o ON oi.order_id = o.order_id
        LEFT JOIN reviews r ON o.order_id = r.order_id
        WHERE o.order_status = 'delivered'
        GROUP BY s.seller_id, s.seller_city, s.seller_state
        HAVING COUNT(DISTINCT o.order_id) >= {min_orders_val}
        ORDER BY avg_review DESC, orders DESC
        LIMIT {limit_val}
        """
    
    def _build_top_products_query(self, top_n: int = 20):
        """Top products by revenue"""
        limit_val = top_n or 20
        return f"""
        SELECT
            ct.product_category_name_english AS category,
            oi.product_id,
            SUM(oi.price) AS revenue,
            COUNT(*) AS items_sold,
            AVG(r.review_score) AS avg_review
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.product_id
        LEFT JOIN category_translation ct ON p.product_category_name = ct.product_category_name
        LEFT JOIN orders o ON oi.order_id = o.order_id
        LEFT JOIN reviews r ON o.order_id = r.order_id
        WHERE ct.product_category_name_english IS NOT NULL
          AND o.order_status = 'delivered'
        GROUP BY ct.product_category_name_english, oi.product_id
        HAVING COUNT(*) >= 10
        ORDER BY revenue DESC
        LIMIT {limit_val}
        """
    
    def _build_order_status_breakdown_query(self):
        """Order status distribution"""
        return """
        SELECT 
            o.order_status,
            COUNT(*) AS order_count
        FROM orders o
        GROUP BY o.order_status
        ORDER BY order_count DESC
        LIMIT 20
        """
    
    def _build_repeat_customers_query(self):
        """Repeat customers and their average orders"""
        return """
        WITH customer_orders AS (
            SELECT 
                c.customer_id,
                c.customer_state,
                COUNT(DISTINCT o.order_id) AS orders_count
            FROM customers c
            LEFT JOIN orders o ON c.customer_id = o.customer_id
            GROUP BY c.customer_id, c.customer_state
        )
        SELECT
            customer_state,
            COUNT(*) FILTER (WHERE orders_count >= 2) AS repeat_customers,
            AVG(orders_count) AS avg_orders_per_customer
        FROM customer_orders
        GROUP BY customer_state
        ORDER BY repeat_customers DESC
        LIMIT 27
        """
    
    def _build_category_query(self, tables, filters, top_n: int = 10):
        """Build product category analysis query"""
        limit_val = top_n or 10
        return f"""
        SELECT 
            ct.product_category_name_english as category,
            SUM(oi.price) as revenue,
            COUNT(*) as item_count,
            AVG(oi.price) as avg_price
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.product_id
        LEFT JOIN category_translation ct ON p.product_category_name = ct.product_category_name
        WHERE ct.product_category_name_english IS NOT NULL
        GROUP BY ct.product_category_name_english
        ORDER BY revenue DESC
        LIMIT {limit_val}
        """
    
    def _build_trend_query(self, tables, filters, months: int = 24):
        """Build monthly trend analysis query"""
        months_val = months or 24
        return f"""
        SELECT 
            date_trunc('month', CAST(o.order_purchase_timestamp AS TIMESTAMP)) as month,
            SUM(oi.price + oi.freight_value) as revenue,
            COUNT(DISTINCT o.order_id) as orders
        FROM orders o
        LEFT JOIN order_items oi ON o.order_id = oi.order_id
        WHERE o.order_status = 'delivered'
          AND CAST(o.order_purchase_timestamp AS TIMESTAMP) >= dateadd('month', -{months_val}, current_timestamp)
        GROUP BY date_trunc('month', CAST(o.order_purchase_timestamp AS TIMESTAMP))
        ORDER BY month
        """
    
    def _build_seller_performance_query(self, user_query):
        """Build seller performance analysis with satisfaction and delivery metrics"""
        return """
        SELECT 
            s.seller_state,
            s.seller_city,
            COUNT(DISTINCT s.seller_id) as seller_count,
            AVG(r.review_score) as avg_satisfaction,
            AVG(date_diff('day', CAST(o.order_purchase_timestamp AS DATE), CAST(o.order_delivered_customer_date AS DATE))) as avg_delivery_days,
            SUM(oi.price + oi.freight_value) as total_revenue,
            COUNT(DISTINCT o.order_id) as total_orders
        FROM sellers s
        LEFT JOIN order_items oi ON s.seller_id = oi.seller_id
        LEFT JOIN orders o ON oi.order_id = o.order_id
        LEFT JOIN reviews r ON o.order_id = r.order_id
        WHERE o.order_status = 'delivered' 
        AND o.order_delivered_customer_date IS NOT NULL
        GROUP BY s.seller_state, s.seller_city
        HAVING COUNT(DISTINCT o.order_id) > 10
        ORDER BY avg_satisfaction DESC, avg_delivery_days ASC
        LIMIT 20
        """
    
    def _build_payment_analysis_query(self, user_query):
        """Build payment method trend analysis"""
        return """
        SELECT 
            date_trunc('month', CAST(o.order_purchase_timestamp AS TIMESTAMP)) as month,
            p.payment_type,
            COUNT(DISTINCT o.order_id) as order_count,
            SUM(p.payment_value) as total_payment_value,
            AVG(p.payment_value) as avg_payment_value,
            AVG(p.payment_installments) as avg_installments
        FROM orders o
        LEFT JOIN payments p ON o.order_id = p.order_id
        WHERE p.payment_type IS NOT NULL
        AND p.payment_type IS NOT NULL
        GROUP BY date_trunc('month', CAST(o.order_purchase_timestamp AS TIMESTAMP)), p.payment_type
        ORDER BY month, total_payment_value DESC
        LIMIT 50
        """
    
    def _build_profit_analysis_query(self, user_query):
        """Build profit margin analysis by category"""
        return """
        SELECT 
            ct.product_category_name_english as category,
            COUNT(*) as item_count,
            SUM(oi.price) as total_revenue,
            SUM(oi.freight_value) as total_freight,
            AVG(oi.price) as avg_price,
            AVG(oi.freight_value) as avg_freight,
            (SUM(oi.price) - SUM(oi.freight_value)) / SUM(oi.price) * 100 as profit_margin_percent,
            AVG(r.review_score) as avg_review_score
        FROM order_items oi
        LEFT JOIN products p ON oi.product_id = p.product_id
        LEFT JOIN category_translation ct ON p.product_category_name = ct.product_category_name
        LEFT JOIN orders o ON oi.order_id = o.order_id
        LEFT JOIN reviews r ON o.order_id = r.order_id
        WHERE ct.product_category_name_english IS NOT NULL
        AND o.order_status = 'delivered'
        GROUP BY ct.product_category_name_english
        HAVING COUNT(*) > 100
        ORDER BY profit_margin_percent DESC
        LIMIT 10
        """
    
    def _build_customer_behavior_query(self, user_query):
        """Build customer behavior comparison between states"""
        return """
        SELECT 
            c.customer_state,
            COUNT(DISTINCT c.customer_id) as customer_count,
            COUNT(DISTINCT o.order_id) as total_orders,
            ROUND(COUNT(DISTINCT o.order_id) * 1.0 / COUNT(DISTINCT c.customer_id), 2) as avg_orders_per_customer,
            AVG(oi.price + oi.freight_value) as avg_order_value,
            SUM(oi.price + oi.freight_value) as total_spending,
            ct.product_category_name_english as top_category
        FROM customers c
        LEFT JOIN orders o ON c.customer_id = o.customer_id
        LEFT JOIN order_items oi ON o.order_id = oi.order_id
        LEFT JOIN products p ON oi.product_id = p.product_id
        LEFT JOIN category_translation ct ON p.product_category_name = ct.product_category_name
        WHERE c.customer_state IN ('RJ', 'SP')
        AND o.order_status = 'delivered'
        GROUP BY c.customer_state, ct.product_category_name_english
        ORDER BY c.customer_state, COUNT(*) DESC
        LIMIT 20
        """
    
    def _build_comprehensive_analysis_query(self, user_query):
        """Build comprehensive seller dashboard query"""
        return """
        SELECT 
            s.seller_state,
            COUNT(DISTINCT s.seller_id) as seller_count,
            SUM(oi.price + oi.freight_value) as total_revenue,
            AVG(oi.price + oi.freight_value) as avg_order_value,
            AVG(date_diff('day', CAST(o.order_purchase_timestamp AS DATE), CAST(o.order_delivered_customer_date AS DATE))) as avg_delivery_days,
            AVG(r.review_score) as avg_rating,
            COUNT(DISTINCT o.order_id) as total_orders,
            date_trunc('month', CAST(o.order_purchase_timestamp AS TIMESTAMP)) as month
        FROM sellers s
        LEFT JOIN order_items oi ON s.seller_id = oi.seller_id
        LEFT JOIN orders o ON oi.order_id = o.order_id
        LEFT JOIN reviews r ON o.order_id = r.order_id
        WHERE o.order_status = 'delivered'
        AND o.order_delivered_customer_date IS NOT NULL
        GROUP BY s.seller_state, date_trunc('month', CAST(o.order_purchase_timestamp AS TIMESTAMP))
        HAVING COUNT(DISTINCT o.order_id) > 5
        ORDER BY s.seller_state, month
        LIMIT 50
        """
    
    def _verify_results(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Verify execution results"""
        
        execution_results = None
        for step in context['steps']:
            if step['step_type'] == 'execute' and step['result'].get('execution_results'):
                execution_results = step['result']['execution_results']
                break
        
        if not execution_results:
            return {'success': False, 'error': 'No execution results available'}
        
        verification = {
            'query_successful': False,
            'data_returned': False,
            'chart_created': False,
            'needs_chart': False
        }
        chart_result_inline = None
        
        for result in execution_results:
            if result['type'] == 'query':
                query_result = result['result']
                verification['query_successful'] = query_result.get('success', False)
                verification['data_returned'] = query_result.get('row_count', 0) > 0
                
                # Check if chart should be created
                if (verification['data_returned'] and 
                    not any(r['type'] == 'chart' for r in execution_results)):
                    # Create a default chart now
                    try:
                        chart_result_inline = self.chart_tool.create_chart(
                            data=query_result.get('data', []),
                            columns=query_result.get('columns', []),
                            chart_type='bar'
                        )
                        verification['chart_created'] = chart_result_inline.get('success', False)
                        verification['needs_chart'] = False
                    except Exception:
                        verification['needs_chart'] = False
            
            elif result['type'] == 'chart':
                chart_result = result['result']
                verification['chart_created'] = chart_result.get('success', False)
        
        return {
            'success': True,
            'verification': verification,
            'needs_chart': verification['needs_chart'],
            'chart_result': chart_result_inline,
            'complete': False
        }
    
    def _prepare_response(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Prepare final response"""
        
        # If clarification is needed, surface the question
        interp = None
        for s in context['steps']:
            if s['step_type'] == 'interpret' and s['result'].get('interpretation'):
                interp = s['result']['interpretation']
                break
        if interp and interp.get('needs_clarification'):
            q = interp.get('clarification_question') or "Can you clarify which columns/timeframe you mean?"
            return {
                'success': True,
                'response_ready': True,
                'complete': True,
                'message': q
            }
        
        return {
            'success': True,
            'response_ready': True,
            'complete': True
        }
    
    def _generate_final_response(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Generate the final response to the user"""
        
        user_query = context['user_query']
        steps = context['steps']
        
        # Extract results from execution steps
        query_results = []
        chart_results = []
        
        for step in steps:
            if step['step_type'] == 'execute':
                execution_results = step['result'].get('execution_results', [])
                for result in execution_results:
                    if result['type'] == 'query':
                        query_results.append(result['result'])
                    elif result['type'] == 'chart':
                        chart_results.append(result['result'])
        
        # Build response
        response = {
            'message': '',
            'data': None,
            'chart': None,
            'summary': {}
        }
        
        # Add query results
        if query_results:
            best_result = query_results[0]  # Take first successful result
            if best_result.get('success'):
                response['data'] = {
                    'columns': best_result['columns'],
                    'preview': best_result.get('preview', best_result['data'][:10]),
                    'total_rows': best_result['row_count']
                }
                response['summary']['rows_found'] = best_result['row_count']
        
        # Add chart results
        if chart_results:
            best_chart = chart_results[0]  # Take first successful chart
            if best_chart.get('success'):
                response['chart'] = {
                    'image_base64': best_chart['image_base64'],
                    'caption': best_chart['caption'],
                    'type': best_chart['chart_type']
                }
        else:
            # Maybe verify step created an inline chart
            for step in steps:
                if step['step_type'] == 'verify':
                    vchart = step['result'].get('chart_result')
                    if vchart and vchart.get('success'):
                        response['chart'] = {
                            'image_base64': vchart['image_base64'],
                            'caption': vchart['caption'],
                            'type': vchart['chart_type']
                        }
                        break
        
        # Generate natural language response
        if not response.get('message'):
            # If clarification path, put the question
            interp = None
            for s in steps:
                if s['step_type'] == 'interpret' and s['result'].get('interpretation'):
                    interp = s['result']['interpretation']
                    break
            if interp and interp.get('needs_clarification'):
                response['message'] = interp.get('clarification_question') or "Could you clarify what you want to see?"
            else:
                response['message'] = self._generate_response_message(user_query, response)
        
        return response
    
    def _generate_response_message(self, user_query: str, response_data: Dict[str, Any]) -> str:
        """Generate natural language response message using LLM"""
        
        # Create context for LLM response generation
        context_info = []
        
        if response_data.get('data'):
            rows = response_data['data']['total_rows']
            columns = response_data['data']['columns']
            preview = response_data['data']['preview']
            context_info.append(f"Query returned {rows} rows with columns: {columns}")
            context_info.append(f"Sample data: {preview[:3] if preview else 'No data'}")
        
        if response_data.get('chart'):
            chart_type = response_data['chart']['type']
            context_info.append(f"Generated {chart_type} chart for visualization")
        
        if not context_info:
            context_info.append("Query processed but no specific results found")
        
        # Create LLM prompt for response generation
        prompt = f"""You are a helpful data analyst assistant. Generate a natural, conversational response to the user's query.

User Query: "{user_query}"

Query Results:
{chr(10).join(context_info)}

Generate a friendly, informative response that:
1. Directly answers the user's question
2. Mentions key findings from the data
3. Is conversational and helpful
4. Keeps it concise (1-2 sentences)

Response:"""

        try:
            # Log LLM interaction for response generation
            test_logger.log_llm_interaction(prompt, "", "gemini-2.5-flash")
            
            response = self.model.generate_content(prompt)
            response_text = response.text.strip()
            
            # Log LLM response
            test_logger.log_llm_interaction(prompt, response_text, "gemini-2.5-flash")
            
            return response_text
            
        except Exception as e:
            # Fallback to simple message if LLM fails
            if response_data.get('data'):
                rows = response_data['data']['total_rows']
                return f"I found {rows} records matching your query."
            else:
                return "I processed your query but didn't find specific results to display."
