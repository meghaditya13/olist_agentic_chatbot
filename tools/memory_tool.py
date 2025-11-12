from typing import Dict, List, Any, Optional
import json
from datetime import datetime

class MemoryTool:
    """Tool for managing session memory and context"""
    
    def __init__(self):
        self.sessions = {}  # session_id -> session_data
        self.max_history = 10  # Keep last 10 interactions per session
    
    def create_session(self, session_id: str) -> Dict[str, Any]:
        """Create a new chat session"""
        self.sessions[session_id] = {
            'created_at': datetime.now().isoformat(),
            'last_updated': datetime.now().isoformat(),
            'query_history': [],
            'context': {
                'last_tables': [],
                'last_filters': [],
                'last_group_by': [],
                'last_chart_spec': None,
                'preferred_chart_type': None,
                'common_columns': []
            },
            'conversation_flow': []
        }
        
        return {
            'success': True,
            'session_id': session_id,
            'message': 'New session created'
        }
    
    def get_session(self, session_id: str) -> Dict[str, Any]:
        """Get session data"""
        if session_id not in self.sessions:
            return {
                'success': False,
                'error': f'Session {session_id} not found'
            }
        
        return {
            'success': True,
            'session_data': self.sessions[session_id]
        }
    
    def update_context(self, session_id: str, context_updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update session context with new information"""
        if session_id not in self.sessions:
            self.create_session(session_id)
        
        session = self.sessions[session_id]
        session['last_updated'] = datetime.now().isoformat()
        
        # Update context fields
        for key, value in context_updates.items():
            if key in session['context']:
                session['context'][key] = value
        
        return {
            'success': True,
            'updated_context': session['context']
        }
    
    def add_query_to_history(self, session_id: str, query_info: Dict[str, Any]) -> Dict[str, Any]:
        """Add a query and its results to session history"""
        if session_id not in self.sessions:
            self.create_session(session_id)
        
        session = self.sessions[session_id]
        
        # Add timestamp
        query_info['timestamp'] = datetime.now().isoformat()
        
        # Add to history
        session['query_history'].append(query_info)
        
        # Keep only last N queries
        if len(session['query_history']) > self.max_history:
            session['query_history'] = session['query_history'][-self.max_history:]
        
        # Update context based on query
        self._update_context_from_query(session, query_info)
        
        return {
            'success': True,
            'history_length': len(session['query_history'])
        }
    
    def _update_context_from_query(self, session: Dict[str, Any], query_info: Dict[str, Any]):
        """Update session context based on executed query"""
        context = session['context']
        
        # Extract tables used
        if 'tables_used' in query_info:
            context['last_tables'] = query_info['tables_used']
        
        # Extract filters
        if 'filters' in query_info:
            context['last_filters'] = query_info['filters']
        
        # Extract group by columns
        if 'group_by' in query_info:
            context['last_group_by'] = query_info['group_by']
        
        # Track commonly used columns
        if 'columns_used' in query_info:
            for col in query_info['columns_used']:
                if col not in context['common_columns']:
                    context['common_columns'].append(col)
        
        # Update chart preferences
        if 'chart_created' in query_info and query_info['chart_created']:
            context['last_chart_spec'] = query_info.get('chart_spec')
            if 'chart_type' in query_info:
                context['preferred_chart_type'] = query_info['chart_type']
    
    def get_context_suggestions(self, session_id: str, current_query: str) -> Dict[str, Any]:
        """Get context-based suggestions for the current query"""
        if session_id not in self.sessions:
            return {
                'success': False,
                'error': 'No session context available'
            }
        
        session = self.sessions[session_id]
        context = session['context']
        suggestions = []
        
        # Suggest reusing last tables
        if context['last_tables'] and 'same' in current_query.lower():
            suggestions.append({
                'type': 'table_reuse',
                'suggestion': f"Continue with tables: {', '.join(context['last_tables'])}",
                'tables': context['last_tables']
            })
        
        # Suggest similar filters
        if context['last_filters'] and any(word in current_query.lower() for word in ['filter', 'where', 'condition']):
            suggestions.append({
                'type': 'filter_reuse',
                'suggestion': f"Apply similar filters: {', '.join(context['last_filters'])}",
                'filters': context['last_filters']
            })
        
        # Suggest chart creation if none mentioned
        if 'chart' not in current_query.lower() and 'plot' not in current_query.lower():
            if context['preferred_chart_type']:
                suggestions.append({
                    'type': 'chart_suggestion',
                    'suggestion': f"Create a {context['preferred_chart_type']} chart?",
                    'chart_type': context['preferred_chart_type']
                })
        
        # Suggest commonly used columns
        if context['common_columns']:
            suggestions.append({
                'type': 'column_suggestion',
                'suggestion': f"Frequently used columns: {', '.join(context['common_columns'][:5])}",
                'columns': context['common_columns'][:5]
            })
        
        return {
            'success': True,
            'suggestions': suggestions,
            'context_available': True
        }
    
    def add_conversation_step(self, session_id: str, step_info: Dict[str, Any]) -> Dict[str, Any]:
        """Add a conversation step to track the flow"""
        if session_id not in self.sessions:
            self.create_session(session_id)
        
        session = self.sessions[session_id]
        
        step_info['timestamp'] = datetime.now().isoformat()
        session['conversation_flow'].append(step_info)
        
        # Keep conversation flow manageable
        if len(session['conversation_flow']) > 20:
            session['conversation_flow'] = session['conversation_flow'][-20:]
        
        return {
            'success': True,
            'step_added': step_info.get('step_type', 'unknown')
        }
    
    def get_recent_queries(self, session_id: str, limit: int = 5) -> Dict[str, Any]:
        """Get recent queries from session history"""
        if session_id not in self.sessions:
            return {
                'success': False,
                'error': 'Session not found',
                'queries': []
            }
        
        session = self.sessions[session_id]
        recent_queries = session['query_history'][-limit:] if session['query_history'] else []
        
        return {
            'success': True,
            'queries': recent_queries,
            'total_queries': len(session['query_history'])
        }
    
    def clear_session(self, session_id: str) -> Dict[str, Any]:
        """Clear session data"""
        if session_id in self.sessions:
            del self.sessions[session_id]
            return {
                'success': True,
                'message': f'Session {session_id} cleared'
            }
        
        return {
            'success': False,
            'error': 'Session not found'
        }
    
    def get_session_summary(self, session_id: str) -> Dict[str, Any]:
        """Get summary of session activity"""
        if session_id not in self.sessions:
            return {
                'success': False,
                'error': 'Session not found'
            }
        
        session = self.sessions[session_id]
        
        # Analyze query patterns
        query_types = {}
        tables_used = set()
        
        for query in session['query_history']:
            query_type = query.get('query_type', 'unknown')
            query_types[query_type] = query_types.get(query_type, 0) + 1
            
            if 'tables_used' in query:
                tables_used.update(query['tables_used'])
        
        return {
            'success': True,
            'session_id': session_id,
            'created_at': session['created_at'],
            'last_updated': session['last_updated'],
            'total_queries': len(session['query_history']),
            'query_types': query_types,
            'tables_accessed': list(tables_used),
            'conversation_steps': len(session['conversation_flow']),
            'context_summary': {
                'last_tables': session['context']['last_tables'],
                'preferred_chart_type': session['context']['preferred_chart_type'],
                'common_columns_count': len(session['context']['common_columns'])
            }
        }
