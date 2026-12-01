"""Schema and join hints used by the SQL planner."""

TABLES = {
    "customers": {
        "description": "One row per customer account; links orders to a unique individual via customer_unique_id.",
        "columns": [
            "customer_id",
            "customer_unique_id",
            "customer_zip_code_prefix",
            "customer_city",
            "customer_state"
        ],
        "join_hints": [
            "JOIN orders ON customers.customer_id = orders.customer_id",
            "JOIN geolocation ON customers.customer_zip_code_prefix = geolocation.geolocation_zip_code_prefix"
        ]
    },
    "geolocation": {
        "description": "Latitude/longitude lookup table keyed by Brazilian zip-code prefix; multiple coordinate records may exist per prefix.",
        "columns": [
            "geolocation_zip_code_prefix",
            "geolocation_lat",
            "geolocation_lng",
            "geolocation_city",
            "geolocation_state"
        ],
        "join_hints": [
            "JOIN customers ON geolocation.geolocation_zip_code_prefix = customers.customer_zip_code_prefix",
            "JOIN sellers ON geolocation.geolocation_zip_code_prefix = sellers.seller_zip_code_prefix",
            "Use AVG(geolocation_lat) / AVG(geolocation_lng) when aggregating per zip prefix."
        ]
    },
    "orders": {
        "description": "One row per order; tracks the full order lifecycle from purchase to delivery.",
        "columns": [
            "order_id",
            "customer_id",
            "order_status",
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date"
        ],
        "join_hints": [
            "JOIN customers ON orders.customer_id = customers.customer_id",
            "JOIN order_items ON orders.order_id = order_items.order_id",
            "JOIN order_payments ON orders.order_id = order_payments.order_id",
            "JOIN order_reviews ON orders.order_id = order_reviews.order_id",
            "Filter by order_status = 'delivered' for completed-order analyses.",
            "Use DATE_TRUNC('month', order_purchase_timestamp) to group by month."
        ]
    },
    "order_items": {
        "description": "One row per item within an order; an order can contain multiple items from different sellers.",
        "columns": [
            "order_id",
            "order_item_id",
            "product_id",
            "seller_id",
            "shipping_limit_date",
            "price",
            "freight_value"
        ],
        "join_hints": [
            "JOIN orders ON order_items.order_id = orders.order_id",
            "JOIN products ON order_items.product_id = products.product_id",
            "JOIN sellers ON order_items.seller_id = sellers.seller_id",
            "SUM(price) gives gross merchandise value (GMV); SUM(price + freight_value) gives total order value."
        ]
    },
    "order_payments": {
        "description": "Payment transactions for each order; an order may have multiple payment rows (installments or mixed payment types).",
        "columns": [
            "order_id",
            "payment_sequential",
            "payment_type",
            "payment_installments",
            "payment_value"
        ],
        "join_hints": [
            "JOIN orders ON order_payments.order_id = orders.order_id",
            "SUM(payment_value) per order_id gives total payment; GROUP BY payment_type to analyse payment-method mix."
        ]
    },
    "order_reviews": {
        "description": "Customer satisfaction surveys submitted after delivery; one review per order.",
        "columns": [
            "review_id",
            "order_id",
            "review_score",
            "review_comment_title",
            "review_comment_message",
            "review_creation_date",
            "review_answer_timestamp"
        ],
        "join_hints": [
            "JOIN orders ON order_reviews.order_id = orders.order_id",
            "AVG(review_score) measures average satisfaction; filter review_score IN (1, 2) for negative reviews."
        ]
    },
    "products": {
        "description": "Product catalogue with physical dimensions, weight, and category information.",
        "columns": [
            "product_id",
            "product_category_name",
            "product_name_lenght",
            "product_description_lenght",
            "product_photos_qty",
            "product_weight_g",
            "product_length_cm",
            "product_height_cm",
            "product_width_cm"
        ],
        "join_hints": [
            "JOIN order_items ON products.product_id = order_items.product_id",
            "JOIN product_category_name_translation ON products.product_category_name = product_category_name_translation.product_category_name",
            "Use product_category_name_translation to get English category names for display."
        ]
    },
    "sellers": {
        "description": "Seller (merchant) registry with location information.",
        "columns": [
            "seller_id",
            "seller_zip_code_prefix",
            "seller_city",
            "seller_state"
        ],
        "join_hints": [
            "JOIN order_items ON sellers.seller_id = order_items.seller_id",
            "JOIN geolocation ON sellers.seller_zip_code_prefix = geolocation.geolocation_zip_code_prefix"
        ]
    },
    "product_category_name_translation": {
        "description": "Mapping from Portuguese product category names to English equivalents.",
        "columns": [
            "product_category_name",
            "product_category_name_english"
        ],
        "join_hints": [
            "JOIN products ON product_category_name_translation.product_category_name = products.product_category_name",
            "Always join this table when displaying category names to end users so English names are shown."
        ]
    }
}


def system_prompt() -> str:
    """Return the full LLM system instruction string for plan_call.

    Serialises TABLES into a readable schema block and appends SQL dialect
    rules, behavioural rules, and repair-pass instructions.
    """
    lines: list[str] = []

    lines.append("You are a text-to-SQL assistant for the Olist e-commerce dataset.")
    lines.append("The database contains the following tables:\n")

    for table_name, meta in TABLES.items():
        columns = ", ".join(meta["columns"])
        lines.append(f"{table_name}({columns}): {meta['description']}")
        lines.extend(meta["join_hints"])

    # SQL dialect instruction
    lines.append("Generate DuckDB SQL only.")
    lines.append(
        "DuckDB dialect notes: use DATE_TRUNC, STRFTIME, EPOCH, and other DuckDB-specific "
        "functions where appropriate. All table names above are the exact names to use in FROM/JOIN clauses."
    )
    lines.append("")

    # Behavioural rules
    lines.append("## Response rules")
    lines.append(
        '- Return status="sql" with a valid SELECT statement when the question is fully '
        "answerable from the catalog above."
    )
    lines.append(
        '- Return status="clarify" with a clarifying_question when a required filter or '
        "detail (e.g. a specific date range, state, or category) is absent and without it "
        "the query would return meaningless results."
    )
    lines.append(
        '- Return status="refuse" with a refusal_reason for any request that involves '
        "INSERT, UPDATE, DELETE, DROP, CREATE, ALTER, TRUNCATE, or any other write or DDL operation."
    )
    lines.append(
        "- Set needs_summary=true only for open-ended or analytical questions where a "
        'narrative interpretation adds value (e.g. "what stands out?", "summarise trends"). '
        "For targeted factual queries (e.g. counts, totals, specific lookups) set needs_summary=false."
    )
    lines.append(
        "- Always populate the tables list with every table name referenced in the SQL."
    )
    lines.append("")

    lines.append("Default chart to null unless the user asks for a visualization. For a table or chart request alone, set needs_summary=false.")

    # Repair-pass instruction
    lines.append("## Repair pass")
    lines.append(
        "When the contents of this conversation include a previous SQL attempt and an error "
        "message, you are on a repair pass. Analyse the error, fix the SQL, and return "
        'status="sql" with the corrected query. Do not return status="clarify" or '
        'status="refuse" on a repair pass unless the original question itself is a write/DDL request.'
    )

    return "\n".join(lines)

# Cache the system prompt at import time.
_SYSTEM_PROMPT: str = system_prompt()


def get_system_prompt() -> str:
    """Return the cached system prompt."""
    return _SYSTEM_PROMPT
