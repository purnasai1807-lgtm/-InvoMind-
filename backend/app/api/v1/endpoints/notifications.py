"""
In-app Notification endpoints (`/api/v1/notifications`).
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.approval import NotificationResponse, PaginatedNotificationsResponse
from app.schemas.auth import MessageResponse
from app.services.approval_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get(
    "",
    response_model=PaginatedNotificationsResponse,
    status_code=status.HTTP_200_OK,
    summary="List notifications for the authenticated user",
)
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedNotificationsResponse:
    return NotificationService(db).list_my_notifications(
        current_user, unread_only=unread_only, limit=limit
    )


@router.post(
    "/read-all",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark all unread notifications as read for the authenticated user",
)
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    marked = NotificationService(db).mark_all_as_read(current_user)
    return MessageResponse(
        message=f"Marked {marked} notification(s) as read.",
        detail=str(marked),
    )


@router.post(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark a notification as read",
)
async def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    return NotificationService(db).mark_as_read(current_user, notification_id)
