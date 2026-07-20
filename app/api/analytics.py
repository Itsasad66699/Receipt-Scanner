from fastapi import APIRouter, Depends
from typing import List

from app.api.auth import get_current_user
from app.core.database import get_db
from app.models.schemas import AnalyticsSummary, StoreSpending, MonthlySpending, TopItem

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
async def get_analytics_summary(current_user: dict = Depends(get_current_user)):
    """
    Get overall spending summary for the current user.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT 
                SUM(grand_total) as total_spent,
                COUNT(id) as total_receipts,
                AVG(grand_total) as average_receipt_total,
                MIN(date) as min_date,
                MAX(date) as max_date
            FROM receipts
            WHERE user_id = ?
            """,
            (current_user["id"],),
        )
        row = cursor.fetchone()
        
        total_receipts = row["total_receipts"] or 0
        total_spent = row["total_spent"] or 0.0
        average_receipt_total = row["average_receipt_total"] or 0.0
        
        return AnalyticsSummary(
            total_spent=round(total_spent, 2),
            total_receipts=total_receipts,
            average_receipt_total=round(average_receipt_total, 2),
            min_date=row["min_date"],
            max_date=row["max_date"]
        )


@router.get("/by-store", response_model=List[StoreSpending])
async def get_spending_by_store(current_user: dict = Depends(get_current_user)):
    """
    Get spending grouped by store for the current user.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT 
                store,
                SUM(grand_total) as total_spent,
                COUNT(id) as receipt_count
            FROM receipts
            WHERE user_id = ?
            GROUP BY store
            ORDER BY total_spent DESC
            """,
            (current_user["id"],),
        )
        rows = cursor.fetchall()
        
        return [
            StoreSpending(
                store=row["store"] or "Unknown",
                total_spent=round(row["total_spent"] or 0.0, 2),
                receipt_count=row["receipt_count"] or 0
            ) for row in rows
        ]


@router.get("/by-month", response_model=List[MonthlySpending])
async def get_spending_by_month(current_user: dict = Depends(get_current_user)):
    """
    Get spending grouped by month (YYYY-MM) for the current user.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT 
                strftime('%Y-%m', date) as month,
                SUM(grand_total) as total_spent,
                COUNT(id) as receipt_count
            FROM receipts
            WHERE user_id = ? AND date IS NOT NULL AND date != ''
            GROUP BY strftime('%Y-%m', date)
            ORDER BY month ASC
            """,
            (current_user["id"],),
        )
        rows = cursor.fetchall()
        
        return [
            MonthlySpending(
                month=row["month"],
                total_spent=round(row["total_spent"] or 0.0, 2),
                receipt_count=row["receipt_count"] or 0
            ) for row in rows
        ]


@router.get("/top-items", response_model=List[TopItem])
async def get_top_items(limit: int = 10, current_user: dict = Depends(get_current_user)):
    """
    Get the top most frequently purchased or most expensive items.
    Sorted by total spent on that item.
    """
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute(
            """
            SELECT 
                ri.name,
                SUM(ri.quantity) as total_quantity,
                SUM(ri.total) as total_spent
            FROM receipt_items ri
            JOIN receipts r ON ri.receipt_id = r.id
            WHERE r.user_id = ?
            GROUP BY ri.name
            ORDER BY total_spent DESC
            LIMIT ?
            """,
            (current_user["id"], limit),
        )
        rows = cursor.fetchall()
        
        return [
            TopItem(
                name=row["name"],
                total_quantity=round(row["total_quantity"] or 0.0, 2),
                total_spent=round(row["total_spent"] or 0.0, 2)
            ) for row in rows
        ]
