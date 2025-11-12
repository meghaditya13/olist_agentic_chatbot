from typing import Dict, List, Any, Optional
from data_layer import OlistDataLayer

class SchemaTool:
    """Tool for providing schema information and table relationships"""
    
    def __init__(self, data_layer: OlistDataLayer):
        self.data_layer = data_layer
    
    def get_full_schema(self) -> Dict[str, Any]:
        """Get complete schema information with relationships"""
        schema_info = self.data_layer.get_schema_info()
        
        # Add sample data for each table
        for table_name in schema_info['tables'].keys():
            sample_data = self.data_layer.get_sample_data(table_name, limit=3)
            if sample_data['success']:
                schema_info['tables'][table_name]['sample_data'] = sample_data['data']
                schema_info['tables'][table_name]['sample_columns'] = sample_data['columns']
        
        return schema_info
    
    def get_table_info(self, table_name: str) -> Dict[str, Any]:
        """Get detailed information about a specific table"""
        if table_name not in self.data_layer.tables:
            return {
                'success': False,
                'error': f'Table "{table_name}" not found',
                'available_tables': list(self.data_layer.tables.keys())
            }
        
        # Get basic table stats
        stats = self.data_layer.get_table_stats(table_name)
        if not stats['success']:
            return stats
        
        # Get sample data
        sample_data = self.data_layer.get_sample_data(table_name, limit=5)
        
        # Get relationships
        relationships = self.data_layer._get_relationships().get(table_name, {})
        
        return {
            'success': True,
            'table_name': table_name,
            'row_count': stats['row_count'],
            'columns': stats['columns'],
            'column_types': stats['column_types'],
            'sample_data': sample_data['data'] if sample_data['success'] else [],
            'relationships': relationships,
            'description': self._get_table_description(table_name)
        }
    
    def _get_table_description(self, table_name: str) -> str:
        """Get human-readable description of table purpose"""
        descriptions = {
            'customers': 'Customer information including location and unique identifiers',
            'orders': 'Order details with timestamps, status, and customer references',
            'order_items': 'Individual items within orders with pricing and seller info',
            'products': 'Product catalog with categories, dimensions, and attributes',
            'sellers': 'Seller information and location data',
            'payments': 'Payment methods, installments, and transaction values',
            'reviews': 'Customer reviews with scores and comments',
            'geolocation': 'Geographic coordinates for Brazilian zip codes',
            'category_translation': 'Product category names in Portuguese and English'
        }
        return descriptions.get(table_name, 'No description available')
    
    def find_join_path(self, table1: str, table2: str) -> List[Dict[str, str]]:
        """Find the join path between two tables"""
        relationships = self.data_layer._get_relationships()
        
        # Direct relationship check
        if table1 in relationships and table2 in relationships[table1].get('referenced_by', []):
            return [{'from': table1, 'to': table2, 'type': 'direct'}]
        
        if table2 in relationships and table1 in relationships[table2].get('referenced_by', []):
            return [{'from': table2, 'to': table1, 'type': 'direct'}]
        
        # Common join paths for Olist schema
        join_paths = {
            ('customers', 'orders'): [{'from': 'customers', 'to': 'orders', 'on': 'customer_id'}],
            ('orders', 'order_items'): [{'from': 'orders', 'to': 'order_items', 'on': 'order_id'}],
            ('orders', 'payments'): [{'from': 'orders', 'to': 'payments', 'on': 'order_id'}],
            ('orders', 'reviews'): [{'from': 'orders', 'to': 'reviews', 'on': 'order_id'}],
            ('order_items', 'products'): [{'from': 'order_items', 'to': 'products', 'on': 'product_id'}],
            ('order_items', 'sellers'): [{'from': 'order_items', 'to': 'sellers', 'on': 'seller_id'}],
            ('products', 'category_translation'): [{'from': 'products', 'to': 'category_translation', 'on': 'product_category_name'}],
            ('customers', 'geolocation'): [{'from': 'customers', 'to': 'geolocation', 'on': 'customer_zip_code_prefix = geolocation_zip_code_prefix'}],
            ('sellers', 'geolocation'): [{'from': 'sellers', 'to': 'geolocation', 'on': 'seller_zip_code_prefix = geolocation_zip_code_prefix'}]
        }
        
        # Check both directions
        path_key = (table1, table2)
        reverse_key = (table2, table1)
        
        if path_key in join_paths:
            return join_paths[path_key]
        elif reverse_key in join_paths:
            # Reverse the path
            return [{'from': p['to'], 'to': p['from'], 'on': p['on']} for p in reversed(join_paths[reverse_key])]
        
        # Multi-hop paths (through orders as central hub)
        if table1 != 'orders' and table2 != 'orders':
            path1 = self.find_join_path(table1, 'orders')
            path2 = self.find_join_path('orders', table2)
            if path1 and path2:
                return path1 + path2
        
        return []
    
    def get_column_info(self, table_name: str, column_name: str) -> Dict[str, Any]:
        """Get detailed information about a specific column"""
        if table_name not in self.data_layer.tables:
            return {'success': False, 'error': f'Table "{table_name}" not found'}
        
        table_info = self.data_layer.schema_info[table_name]
        
        if column_name not in table_info['columns']:
            return {
                'success': False, 
                'error': f'Column "{column_name}" not found in table "{table_name}"',
                'available_columns': table_info['columns']
            }
        
        col_index = table_info['columns'].index(column_name)
        col_type = table_info['types'][col_index]
        
        # Get sample values
        sample_query = f"SELECT DISTINCT {column_name} FROM {table_name} WHERE {column_name} IS NOT NULL LIMIT 10"
        sample_result = self.data_layer.execute_query(sample_query)
        
        return {
            'success': True,
            'table_name': table_name,
            'column_name': column_name,
            'data_type': col_type,
            'sample_values': [row[0] for row in sample_result['data']] if sample_result['success'] else [],
            'description': self._get_column_description(table_name, column_name)
        }
    
    def _get_column_description(self, table_name: str, column_name: str) -> str:
        """Get human-readable description of column meaning"""
        descriptions = {
            'customer_id': 'Unique identifier for customers',
            'order_id': 'Unique identifier for orders',
            'product_id': 'Unique identifier for products',
            'seller_id': 'Unique identifier for sellers',
            'review_score': 'Customer satisfaction rating (1-5)',
            'price': 'Item price in Brazilian Real',
            'freight_value': 'Shipping cost for the item',
            'payment_value': 'Payment transaction amount',
            'order_purchase_timestamp': 'When the order was placed',
            'order_delivered_customer_date': 'When order was delivered to customer',
            'product_category_name': 'Product category in Portuguese',
            'product_category_name_english': 'Product category in English',
            'customer_state': 'Customer state/region in Brazil',
            'seller_state': 'Seller state/region in Brazil'
        }
        return descriptions.get(column_name, f'Column {column_name} in table {table_name}')
    
    def get_available_tables(self) -> List[str]:
        """Get list of all available tables"""
        return list(self.data_layer.tables.keys())
    
    def search_columns(self, search_term: str) -> List[Dict[str, str]]:
        """Search for columns containing the search term"""
        results = []
        search_term = search_term.lower()
        
        for table_name, table_info in self.data_layer.schema_info.items():
            for column in table_info['columns']:
                if search_term in column.lower():
                    results.append({
                        'table': table_name,
                        'column': column,
                        'type': table_info['types'][table_info['columns'].index(column)]
                    })
        
        return results
