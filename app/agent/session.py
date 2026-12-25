"""Persistence helpers for one chat session per user: short history and pending preview."""

from sqlalchemy.orm import Session

from app.models import AgentSession, utcnow

MAX_HISTORY_MESSAGES = 20


def get_session(db: Session, user_id: str) -> AgentSession:
    session = db.get(AgentSession, user_id)
    if session is None:
        session = AgentSession(
            user_id=user_id,
            history=[],
            pending_requires_high_value=False,
            pending_first_confirmed=False,
            updated_at=utcnow(),
        )
        db.add(session)
        db.commit()
        db.refresh(session)
    return session


def save_history(db: Session, session: AgentSession, user_text: str, assistant_text: str) -> None:
    history = list(session.history or [])
    history.append({"role": "user", "text": user_text})
    history.append({"role": "assistant", "text": assistant_text})
    session.history = history[-MAX_HISTORY_MESSAGES:]
    session.updated_at = utcnow()
    db.commit()


def remember_preview(db: Session, session: AgentSession, preview) -> None:
    session.pending_confirmation_id = preview.confirmation_id
    session.pending_total = preview.total
    session.pending_requires_high_value = preview.requires_high_value_confirm
    session.pending_first_confirmed = False
    session.updated_at = utcnow()
    db.commit()


def clear_pending(db: Session, session: AgentSession) -> None:
    if session.pending_confirmation_id is None:
        return
    session.pending_confirmation_id = None
    session.pending_total = None
    session.pending_requires_high_value = False
    session.pending_first_confirmed = False
    session.updated_at = utcnow()
    db.commit()


def reset_session(db: Session, user_id: str) -> None:
    session = db.get(AgentSession, user_id)
    if session is None:
        return
    session.history = []
    session.pending_confirmation_id = None
    session.pending_total = None
    session.pending_requires_high_value = False
    session.pending_first_confirmed = False
    session.updated_at = utcnow()
    db.commit()
