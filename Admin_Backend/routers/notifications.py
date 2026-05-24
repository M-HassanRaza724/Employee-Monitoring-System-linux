from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from database import get_db
from models import Notification
import schemas


router = APIRouter(prefix="/api/admin", tags=["Admin Notifications"])


def _serialize_notification(notification: Notification) -> dict[str, Any]:
    return {
        "id": notification.id,
        "message": notification.message,
        "type": notification.type,
        "timestamp": notification.timestamp.isoformat() if notification.timestamp else None,
        "isRead": notification.isRead,
    }


@router.get("/notifications", response_model=list[schemas.NotificationResponse])
def list_notifications(db: Session = Depends(get_db)):
    """Return notifications newest first for the admin dashboard."""
    return db.query(Notification).order_by(Notification.timestamp.desc()).all()


@router.post("/notifications", response_model=schemas.NotificationResponse, status_code=201)
def create_notification(payload: schemas.NotificationCreate, db: Session = Depends(get_db)):
    """Create a notification record that can be consumed by the admin UI."""
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=60)
    
    existing = db.query(Notification).filter(
        Notification.message == payload.message.strip(),
        Notification.timestamp >= cutoff
    ).first()
    
    if existing:
        return existing
        
    notification = Notification(message=payload.message.strip(), type=payload.type.strip(), is_read=False)
    db.add(notification)
    db.commit()
    db.refresh(notification)
    return notification


@router.post("/notifications/read-all")
def mark_all_notifications_read(db: Session = Depends(get_db)):
    """Mark all unread notifications as read."""
    db.query(Notification).filter(Notification.is_read == False).update({"is_read": True})
    db.commit()
    return {"status": "success"}


@router.delete("/notifications/delete-all")
def delete_all_notifications(db: Session = Depends(get_db)):
    """Delete all notifications."""
    db.query(Notification).delete()
    db.commit()
    return {"status": "success"}


@router.post("/notifications/{notification_id}/read", response_model=schemas.NotificationResponse)
def mark_notification_read(notification_id: int, db: Session = Depends(get_db)):
    """Mark a notification as read for the optimistic UI flow."""
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found.")

    notification.isRead = True
    db.commit()
    db.refresh(notification)
    return notification


@router.get("/notifications/stream")
async def stream_notifications(request: Request, db: Session = Depends(get_db)):
    """Emit the current notification list over SSE so the UI can refresh in place."""

    async def event_generator():
        while True:
            if await request.is_disconnected():
                break

            notifications = db.query(Notification).order_by(Notification.timestamp.desc()).all()
            payload = json.dumps([_serialize_notification(notification) for notification in notifications], default=str)
            yield f"data: {payload}\n\n"
            await asyncio.sleep(5)

    return StreamingResponse(event_generator(), media_type="text/event-stream")