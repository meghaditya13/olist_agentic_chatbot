import plotly.graph_objects as go
import plotly.express as px
from typing import Dict, List, Any, Optional, Tuple
import pandas as pd
import base64
from io import BytesIO

class ChartTool:
    """Tool for creating charts from query results"""
    
    def __init__(self):
        self.supported_chart_types = ['line', 'bar', 'histogram', 'pie', 'scatter']
        self.default_colors = px.colors.qualitative.Set3
    
    def create_chart(self, 
                    data: List[List[Any]], 
                    columns: List[str],
                    chart_type: str = 'bar',
                    title: Optional[str] = None,
                    x_column: Optional[str] = None,
                    y_column: Optional[str] = None) -> Dict[str, Any]:
        """Create a chart from query result data"""
        
        if not data or not columns:
            return {
                'success': False,
                'error': 'No data provided for chart creation'
            }
        
        # Convert to DataFrame
        df = pd.DataFrame(data, columns=columns)
        
        # Auto-detect columns if not specified
        if not x_column or not y_column:
            x_column, y_column = self._auto_detect_columns(df, chart_type)
        
        # Validate columns exist
        if x_column not in df.columns or y_column not in df.columns:
            return {
                'success': False,
                'error': f'Columns {x_column} or {y_column} not found in data',
                'available_columns': list(df.columns)
            }
        
        try:
            # Create chart based on type
            fig = self._create_chart_by_type(df, chart_type, x_column, y_column, title)
            
            # Convert to image
            try:
                img_bytes = fig.to_image(format="png", width=800, height=600)
                img_base64 = base64.b64encode(img_bytes).decode()
            except Exception:
                return {
                    'success': False,
                    'error': 'Chart image backend unavailable',
                    'caption': 'Chart could not be rendered; image backend missing.',
                    'chart_type': chart_type
                }
            
            # Generate caption
            caption = self._generate_caption(df, chart_type, x_column, y_column)
            
            return {
                'success': True,
                'chart_type': chart_type,
                'image_base64': img_base64,
                'caption': caption,
                'title': title or f'{chart_type.title()} Chart',
                'x_column': x_column,
                'y_column': y_column,
                'data_points': len(df)
            }
            
        except Exception as e:
            return {
                'success': False,
                'error': f'Failed to create chart: {str(e)}'
            }
    
    def _auto_detect_columns(self, df: pd.DataFrame, chart_type: str) -> Tuple[str, str]:
        """Auto-detect appropriate columns for x and y axes"""
        numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
        categorical_cols = df.select_dtypes(include=['object', 'category']).columns.tolist()
        
        # Default selections based on chart type
        if chart_type == 'histogram':
            # For histogram, we only need one numeric column
            x_col = numeric_cols[0] if numeric_cols else df.columns[0]
            return x_col, x_col
        
        elif chart_type in ['bar', 'pie']:
            # For bar/pie: categorical x, numeric y
            x_col = categorical_cols[0] if categorical_cols else df.columns[0]
            y_col = numeric_cols[0] if numeric_cols else df.columns[-1]
            
        elif chart_type in ['line', 'scatter']:
            # For line/scatter: prefer numeric for both, or date/numeric
            if len(numeric_cols) >= 2:
                x_col, y_col = numeric_cols[0], numeric_cols[1]
            else:
                x_col = df.columns[0]
                y_col = numeric_cols[0] if numeric_cols else df.columns[-1]
        
        else:
            # Default: first column as x, last as y
            x_col = df.columns[0]
            y_col = df.columns[-1]
        
        return x_col, y_col
    
    def _create_chart_by_type(self, df: pd.DataFrame, chart_type: str, 
                             x_column: str, y_column: str, title: str) -> go.Figure:
        """Create specific chart type"""
        
        if chart_type == 'bar':
            fig = px.bar(df, x=x_column, y=y_column, title=title,
                        color_discrete_sequence=self.default_colors)
            
        elif chart_type == 'line':
            fig = px.line(df, x=x_column, y=y_column, title=title,
                         color_discrete_sequence=self.default_colors)
            
        elif chart_type == 'histogram':
            fig = px.histogram(df, x=x_column, title=title,
                              color_discrete_sequence=self.default_colors)
            
        elif chart_type == 'pie':
            fig = px.pie(df, names=x_column, values=y_column, title=title,
                        color_discrete_sequence=self.default_colors)
            
        elif chart_type == 'scatter':
            fig = px.scatter(df, x=x_column, y=y_column, title=title,
                           color_discrete_sequence=self.default_colors)
            
        else:
            # Default to bar chart
            fig = px.bar(df, x=x_column, y=y_column, title=title,
                        color_discrete_sequence=self.default_colors)
        
        # Update layout for better appearance
        fig.update_layout(
            font=dict(size=12),
            plot_bgcolor='white',
            paper_bgcolor='white',
            margin=dict(l=50, r=50, t=80, b=50)
        )
        
        return fig
    
    def _generate_caption(self, df: pd.DataFrame, chart_type: str, 
                         x_column: str, y_column: str) -> str:
        """Generate descriptive caption for the chart"""
        
        data_points = len(df)
        
        if chart_type == 'bar':
            if pd.api.types.is_numeric_dtype(df[y_column]):
                total = df[y_column].sum()
                avg = df[y_column].mean()
                return f"Bar chart showing {y_column} by {x_column}. {data_points} categories with total of {total:,.0f} and average of {avg:,.1f}."
            else:
                return f"Bar chart showing {y_column} by {x_column} across {data_points} categories."
        
        elif chart_type == 'line':
            return f"Line chart showing trend of {y_column} over {x_column} with {data_points} data points."
        
        elif chart_type == 'histogram':
            return f"Histogram showing distribution of {x_column} across {data_points} values."
        
        elif chart_type == 'pie':
            return f"Pie chart showing proportion of {y_column} by {x_column} across {data_points} segments."
        
        elif chart_type == 'scatter':
            return f"Scatter plot showing relationship between {x_column} and {y_column} with {data_points} points."
        
        return f"{chart_type.title()} chart with {data_points} data points."
    
    def suggest_chart_type(self, columns: List[str], data: List[List[Any]]) -> Dict[str, Any]:
        """Suggest appropriate chart type based on data characteristics"""
        
        if not data or not columns:
            return {'success': False, 'error': 'No data provided'}
        
        df = pd.DataFrame(data, columns=columns)
        numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
        categorical_cols = df.select_dtypes(include=['object', 'category']).columns.tolist()
        
        suggestions = []
        
        # Single numeric column -> histogram
        if len(numeric_cols) == 1 and len(categorical_cols) == 0:
            suggestions.append({
                'type': 'histogram',
                'reason': 'Single numeric column - good for distribution analysis',
                'confidence': 0.9
            })
        
        # Categorical + numeric -> bar chart
        elif len(categorical_cols) >= 1 and len(numeric_cols) >= 1:
            suggestions.append({
                'type': 'bar',
                'reason': 'Categorical and numeric columns - good for comparison',
                'confidence': 0.8
            })
            
            # If few categories, pie chart is also good
            if len(df) <= 10:
                suggestions.append({
                    'type': 'pie',
                    'reason': 'Few categories with numeric values - good for proportions',
                    'confidence': 0.7
                })
        
        # Multiple numeric columns -> line or scatter
        elif len(numeric_cols) >= 2:
            suggestions.append({
                'type': 'scatter',
                'reason': 'Multiple numeric columns - good for correlation analysis',
                'confidence': 0.7
            })
            
            # If one column looks like time/sequence -> line chart
            for col in df.columns:
                if any(keyword in col.lower() for keyword in ['date', 'time', 'month', 'year', 'day']):
                    suggestions.append({
                        'type': 'line',
                        'reason': 'Time-based data detected - good for trend analysis',
                        'confidence': 0.8
                    })
                    break
        
        # Default suggestion
        if not suggestions:
            suggestions.append({
                'type': 'bar',
                'reason': 'Default choice - versatile for most data types',
                'confidence': 0.5
            })
        
        # Sort by confidence
        suggestions.sort(key=lambda x: x['confidence'], reverse=True)
        
        return {
            'success': True,
            'suggestions': suggestions,
            'recommended': suggestions[0]['type'],
            'data_summary': {
                'rows': len(df),
                'numeric_columns': len(numeric_cols),
                'categorical_columns': len(categorical_cols),
                'total_columns': len(columns)
            }
        }
    
    def create_multiple_charts(self, data: List[List[Any]], columns: List[str], 
                              chart_configs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Create multiple charts from the same data"""
        results = []
        
        for config in chart_configs:
            chart_result = self.create_chart(
                data=data,
                columns=columns,
                chart_type=config.get('type', 'bar'),
                title=config.get('title'),
                x_column=config.get('x_column'),
                y_column=config.get('y_column')
            )
            results.append(chart_result)
        
        return results
