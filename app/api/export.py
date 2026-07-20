import csv
import io
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.auth import get_current_user
from app.core.database import get_db

router = APIRouter(prefix="/api/v1/export", tags=["export"])

@router.get("/csv")
async def export_csv(current_user: dict = Depends(get_current_user)):
    """
    Export all receipts and their items as a CSV file for the authenticated user.
    """
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Write header
    writer.writerow([
        "Receipt ID",
        "Store",
        "Date",
        "Receipt Total",
        "Item Name",
        "Quantity",
        "Item Total"
    ])
    
    with get_db() as db:
        cursor = db.cursor()
        
        # We use a LEFT JOIN to ensure receipts without items are still exported.
        cursor.execute(
            """
            SELECT 
                r.id as receipt_id,
                r.store,
                r.date,
                r.grand_total,
                ri.name as item_name,
                ri.quantity,
                ri.total as item_total
            FROM receipts r
            LEFT JOIN receipt_items ri ON r.id = ri.receipt_id
            WHERE r.user_id = ?
            ORDER BY r.date DESC, r.id DESC
            """,
            (current_user["id"],),
        )
        
        for row in cursor.fetchall():
            writer.writerow([
                row["receipt_id"],
                row["store"] or "",
                row["date"] or "",
                f'{row["grand_total"]:.2f}' if row["grand_total"] is not None else "",
                row["item_name"] or "",
                row["quantity"] or "",
                f'{row["item_total"]:.2f}' if row["item_total"] is not None else ""
            ])
            
    # Seek to the beginning of the StringIO buffer before returning
    output.seek(0)
    
    response = StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv"
    )
    response.headers["Content-Disposition"] = "attachment; filename=receipts_export.csv"
    return response
