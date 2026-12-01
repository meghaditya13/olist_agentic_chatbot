# Olist Agentic Data Chatbot

An intelligent chatbot that answers computational queries across Olist's 9 relational CSV datasets using natural language. Built with LangGraph, DuckDB, and Gemini AI.

## 🚀 Features

- **Natural Language Queries**: Ask questions in plain English about the Olist e-commerce data
- **Multi-table Analytics**: Performs joins, filters, aggregations across all 9 CSV files
- **Interactive Charts**: Generates visualizations (line, bar, histogram, pie, scatter) on request
- **Session Memory**: Remembers context within the same chat session for follow-up queries
- **LangGraph workflow**: Plans and validates SQL, repairs failed queries, and optionally generates charts and summaries
- **Security Guardrails**: SQL injection prevention and query validation
- **Modern Web UI**: Beautiful, responsive chat interface with TailwindCSS

## 🏗️ Architecture

- **Orchestrator**: LangGraph workflow in `app/graph.py`
- **LLM Brain**: Gemini 3.5 Flash-Lite by default. Set `GEMINI_MODEL` to override
- **Tools**: A structured Gemini plan drives SQL validation, DuckDB execution and optional Plotly charts
- **Data Layer**: Each server process loads all nine CSVs into in-memory DuckDB tables at startup. Restart the process after updating a CSV.
- **Interface**: FastAPI web application with real-time chat UI
- **Guardrails**: Security validation, performance limits, and error handling

## 📋 Prerequisites

- Python 3.11 or higher
- Gemini API key 

## 🛠️ Quick Start

### 1. Clone and Setup
```bash
# Install dependencies
pip install -r requirements.txt
```

### 2. Get Gemini API Key
1. Visit [Google AI Studio](https://makersuite.google.com/app/apikey)
2. Create a free API key
3. Set the key in the PowerShell session that starts the app.
```powershell
$env:GEMINI_API_KEY = 'your-api-key-here'
```

### 4. Start the Application
```bash
# Automated startup with checks
python start.py

# Or manual startup
python -m uvicorn app.main:app
``` 

### 5. Open in Browser
Navigate to [http://localhost:8000](http://localhost:8000)

## 📊 Dataset Overview

The Olist dataset contains **100k orders** from 2016-2018 across Brazil with:

### Tables & Relationships
```
orders ⟷ order_items ⟷ products ⟷ category_translation
   ↓         ↓              
customers   sellers
   ↓         ↓
geolocation ←→ geolocation

orders ⟷ payments
orders ⟷ reviews
```

### Key Metrics Available
- **Revenue Analysis**: Total sales, average order value, revenue by state/category
- **Customer Insights**: Geographic distribution, purchase patterns, loyalty
- **Product Performance**: Top categories, pricing analysis, inventory trends  
- **Seller Analytics**: Performance metrics, geographic coverage, ratings
- **Operational KPIs**: Delivery times, payment methods, review scores

## 💬 Example Queries

### Basic Analytics
- "What's the total revenue for 2017?"
- "How many customers are from São Paulo?"
- "Show me the average delivery time by state"

### Advanced Queries
- "Which product categories have the highest profit margins?"
- "Create a chart showing monthly revenue trends"
- "Compare average review scores between different payment methods"
- "Find the top 10 sellers by total sales volume"

### Multi-table Analysis
- "Show revenue by customer state with delivery performance"
- "Analyze the relationship between product price and review scores"
- "Which geographic regions have the fastest delivery times?"

## Runtime behavior

The planner receives the schema and up to six recent turns. The graph validates generated SQL before execution and allows up to two repair calls. Queries without an explicit limit receive a default limit of 500 rows on top-level SELECT statements.

The server logs elapsed time for each chat turn. A turn has a 30-second deadline. DuckDB interrupts individual queries after 15 seconds. Optional summaries have a six-second budget and can run alongside chart rendering.

## 🙏 Acknowledgments

- **Olist**: For providing the Brazilian e-commerce dataset
- **Google**: For Gemini AI API
- **DuckDB**: For fast analytical processing
- **Plotly**: For interactive visualizations
