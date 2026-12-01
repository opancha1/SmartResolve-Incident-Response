from fastapi import APIRouter, Depends, HTTPException
from typing import Literal
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import AvailabilityState, MonitoredEndpoint, SupportConversation, Ticket, TicketMessage, User
from app.schemas import ChatRequest, PortalTicketCreate, TicketMessageCreate, TicketOut
from app.services.clock import wire_utc
from app.services.auth import require_roles
from app.services.availability import effective_status, ticket_matches_building
from app.services.intelligence import calculate_priority, classify_ticket

from app.services.support_knowledge import draft_for, respond

router = APIRouter(prefix="/api/portal", tags=["User portal"])
@router.get("/network-status")
def relevant_network_status(location:str,user:User=Depends(require_roles("user")),db:Session=Depends(get_db)):
    endpoints=db.query(MonitoredEndpoint).filter_by(enabled=True).order_by(MonitoredEndpoint.building).all()
    relevant=[endpoint for endpoint in endpoints if ticket_matches_building(location,endpoint.building)]
    result=[]
    for endpoint in relevant:
        state=db.query(AvailabilityState).filter_by(endpoint_id=endpoint.id).first()
        status,reason=effective_status(state)
        source="Simulated Demo" if endpoint.mode=="demo" else "Live Endpoint"
        item={"building":endpoint.building,"status":status,"source":source,"last_checked_at":wire_utc(state.last_checked_at) if state and state.last_checked_at else None}
        if status=="Offline":
            item["notice"]=(f"A monitored endpoint associated with {endpoint.building} is currently Offline. "
                f"{state.consecutive_failures if state else 0} consecutive failed check(s). "
                f"Source: {source}. Your ticket can still be submitted.")
        elif status=="Unknown":
            item["notice"]=reason or "Availability could not be confirmed. Your ticket can still be submitted."
        result.append(item)
    return result
@router.get("/tickets", response_model=list[TicketOut])
def my_tickets(q: str | None = None, status: str | None = None, user: User = Depends(require_roles("user")), db: Session = Depends(get_db)):
    query = db.query(Ticket).filter(Ticket.owner_id == user.id).order_by(Ticket.created_at.desc())
    if status: query = query.filter(Ticket.status == status)
    tickets = query.all()
    return [t for t in tickets if not q or q.casefold() in f"{t.title} {t.description} {t.location}".casefold()]
@router.post("/tickets", status_code=201, response_model=TicketOut)
def create_my_ticket(data: PortalTicketCreate, user: User = Depends(require_roles("user")), db: Session = Depends(get_db)):
    conversation = None
    if data.assistant_conversation_id:
        db.execute(text("BEGIN IMMEDIATE"))
        conversation = owned_conversation(db, user.id, data.assistant_conversation_id)
        if conversation.ticket_id:
            existing = db.query(Ticket).filter_by(id=conversation.ticket_id, owner_id=user.id).first()
            if existing:
                return existing
    category = data.category or classify_ticket(data.title, data.description)
    ticket = Ticket(**data.model_dump(exclude={"category", "assistant_conversation_id"}), category=category, owner_id=user.id, classification_corrected=bool(data.category),
        priority=calculate_priority(data.affected_users, data.severity, data.location, category == "Security"))
    db.add(ticket)
    if conversation:
        db.flush()
        conversation.ticket_id = ticket.id
        conversation.outcome = "ticket_created"
    db.commit()
    db.refresh(ticket)
    return ticket
@router.get("/tickets/{ticket_id}")
def ticket_detail(ticket_id: int, user: User = Depends(require_roles("user")), db: Session = Depends(get_db)):
    ticket = db.query(Ticket).filter_by(id=ticket_id, owner_id=user.id).first()
    if not ticket: raise HTTPException(404, "Ticket not found")
    messages = db.query(TicketMessage).filter_by(ticket_id=ticket.id).order_by(TicketMessage.created_at).all()
    return {"ticket": TicketOut.model_validate(ticket), "messages":[{"id":m.id,"body":m.body,"created_at":m.created_at,"author":"You" if m.user_id==user.id else "IT Support"} for m in messages]}
@router.post("/tickets/{ticket_id}/messages", status_code=201)
def add_message(ticket_id: int, data: TicketMessageCreate, user: User = Depends(require_roles("user")), db: Session = Depends(get_db)):
    ticket = db.query(Ticket).filter_by(id=ticket_id, owner_id=user.id).first()
    if not ticket: raise HTTPException(404, "Ticket not found")
    message = TicketMessage(ticket_id=ticket_id, user_id=user.id, body=data.body.strip())
    db.add(message); db.commit(); db.refresh(message)
    return {"id":message.id,"body":message.body,"created_at":message.created_at}
def owned_conversation(db, owner_id, conversation_id):
    conversation = db.query(SupportConversation).filter_by(id=conversation_id, owner_id=owner_id).first()
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    return conversation


@router.post("/assistant")
def assistant(data: ChatRequest, user: User = Depends(require_roles("user")), db: Session = Depends(get_db)):
    if data.conversation_id:
        conversation = owned_conversation(db, user.id, data.conversation_id)
        if conversation.outcome in {"resolved", "ticket_created"}:
            raise HTTPException(409, "Start a new conversation for another issue.")
    else:
        conversation = SupportConversation(owner_id=user.id)
        db.add(conversation)

    context, answer = respond(data.message, conversation.context or {})
    transcript = context.get("transcript", [])
    context["transcript"] = [*transcript, {"role": "user", "text": data.message},
                             {"role": "assistant", **answer}][-24:]
    conversation.context = context
    db.commit()
    return {**answer, "conversation_id": conversation.id, "ticket_created": False}


@router.get("/assistant/{conversation_id}")
def assistant_history(conversation_id: int, user: User = Depends(require_roles("user")), db: Session = Depends(get_db)):
    conversation = owned_conversation(db, user.id, conversation_id)
    return {"messages": conversation.context.get("transcript", []), "outcome": conversation.outcome}


@router.post("/assistant/{conversation_id}/{action}")
def assistant_outcome(conversation_id: int, action: Literal["resolved", "unresolved", "draft"],
                      user: User = Depends(require_roles("user")), db: Session = Depends(get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    conversation = owned_conversation(db, user.id, conversation_id)
    if conversation.outcome == "ticket_created" or (conversation.outcome == "resolved" and action != "resolved"):
        raise HTTPException(409, "This conversation is complete.")
    if action != "draft":
        conversation.outcome = action
    if action == "resolved" and not conversation.context.get("article"):
        raise HTTPException(409, "There is no troubleshooting plan to mark resolved.")
    draft = draft_for(conversation.context) if action == "draft" else None
    if draft and conversation.outcome == "unresolved":
        draft["description"] = (draft["description"] + "\nThe requester reports that the issue persists.")[:5000]
    db.commit()
    return {"outcome": conversation.outcome, "draft": draft, "ticket_created": False}
