# backend/main.py
from __future__ import annotations

from typing import List, Optional, Dict, Literal
from datetime import timedelta, date as dt_date, datetime
from decimal import Decimal, ROUND_HALF_UP
from fastapi import Query

from fastapi import FastAPI, Depends, HTTPException, Body
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field, ConfigDict
from sqlalchemy.orm import Session
from sqlalchemy import Enum
from contextlib import asynccontextmanager
import asyncio
from sqlalchemy import text
from fastapi import FastAPI
from database import engine
from database import Base
from database import Base, engine, get_db
from models import (
    User, Group, GroupMember, Expense, ExpenseShare, AuditLog, RecurringExpense
)
from auth import hash_password, verify_password, create_access_token, get_current_user

from decimal import Decimal, ROUND_HALF_UP  # already present

#-------------------- Decimal helper --------------------

def _dec(x) -> Decimal:
    # robust: works if x is float, str, int, or Decimal
    return x if isinstance(x, Decimal) else Decimal(str(x))

#-------------------- FastAPI app and lifespan ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # wait for MySQL to be ready
    for _ in range(30):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            break
        except Exception:
            await asyncio.sleep(1)
    # create tables once DB is reachable
    Base.metadata.create_all(bind=engine)
    yield  # (shutdown code could go after this)

app = FastAPI(title="Splitwise-like API (Iter 1)", lifespan=lifespan)


# ---------- Utilities ----------
def _round2(x: float | Decimal) -> float:
    """Consistent two-decimal rounding for money (ROUND_HALF_UP)."""
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# ---------- Schemas ----------
class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    is_admin: Optional[bool] = None
    model_config = ConfigDict(from_attributes=True)


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class GroupOut(BaseModel):
    id: int
    name: str
    # show human-friendly fields instead of raw created_by id
    created_by_email: Optional[EmailStr] = None
    created_by_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class MemberIn(BaseModel):
    user_id: int
    is_admin: bool = False


class ExpenseShareIn(BaseModel):
    user_id: int
    share_amount: float


class ExpenseIn(BaseModel):
    description: str = ""
    amount: float = Field(gt=0)
    date: dt_date = Field(default_factory=dt_date.today)
    payer_id: int
    # Either provide shares OR set equal_split=True (optionally provide split_user_ids)
    shares: Optional[List[ExpenseShareIn]] = None
    equal_split: bool = False
    split_user_ids: Optional[List[int]] = None


class ExpenseOut(BaseModel):
    id: int
    description: str
    amount: float
    date: dt_date
    payer_id: int
    payer_email: Optional[EmailStr] = None
    created_by_email: Optional[EmailStr] = None
    model_config = ConfigDict(from_attributes=True)

# ---------- Schemas (add these) ----------
class ExpenseShareBreakdown(BaseModel):
    user_id: int
    user_email: Optional[EmailStr] = None
    share_amount: float
#------- schemas added (23.10.2025)
class ExpenseDetailOut(ExpenseOut):
    # inherits: id, description, amount, date, payer_id, payer_email, created_by_email
    shares: List[ExpenseShareBreakdown] = []



class RecurringIn(BaseModel):
    description: str
    amount: float = Field(gt=0)
    payer_id: int
    frequency: Literal["monthly", "weekly", "yearly"] = "monthly"
    active: bool = True


# ---------- Helpers ----------
def ensure_group_admin(db: Session, group_id: int, user_id: int):
    gm = db.query(GroupMember).filter(
        GroupMember.group_id == group_id, GroupMember.user_id == user_id
    ).first()
    if not gm or not gm.is_admin:
        raise HTTPException(status_code=403, detail="Admin privileges required")


# ---------- Audit Logging ----------
def audit(db: Session, group_id: Optional[int], actor_id: int, action: str, details: str):
    """
    Logs an action; will never crash the main request.
    If your DB still has NOT NULL on audit_logs.group_id, we coerce None -> 0.
    """
    try:
        user = db.query(User).filter_by(id=actor_id).first()
        actor_email = user.email if user else f"User {actor_id}"
        full_details = f"actor_email={actor_email}; {details}" if details else f"actor_email={actor_email}"
        safe_gid = 0 if group_id is None else group_id  # safe for schemas with NOT NULL
        db.add(AuditLog(group_id=safe_gid, actor_id=actor_id, action=action, details=full_details))
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[AUDIT-ERROR] {e}")


# ---------- Auth ----------
@app.post("/auth/signup", response_model=UserOut, status_code=201)
def signup(payload: SignupIn, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(email=payload.email, hashed_password=hash_password(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)

    audit(db, None, user.id, "SIGNUP", f"email={user.email}")
    return user

@app.post("/auth/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({"sub": str(user.id)}, expires_delta=timedelta(hours=4))
    audit(db, None, user.id, "LOGIN", f"email={user.email}")
    return TokenOut(access_token=token)


@app.post("/auth/token", response_model=TokenOut)
def login_token(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username).first()
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({"sub": str(user.id)}, expires_delta=timedelta(hours=4))
    audit(db, None, user.id, "LOGIN", f"email={user.email}")
    return TokenOut(access_token=token)


@app.post("/auth/logout")
def logout():
    return {"message": "Logged out (delete token on client)."}


# ---------- Groups ----------
# @app.post("/groups", response_model=GroupOut, status_code=201)
# def create_group(
#     payload: GroupIn,
#     me: User = Depends(get_current_user),
#     db: Session = Depends(get_db)
# ):
#     g = Group(name=payload.name, created_by=me.id)
#     db.add(g)
#     db.commit()
#     db.refresh(g)

#     db.add(GroupMember(group_id=g.id, user_id=me.id, is_admin=True))
#     db.commit()

#     audit(db, g.id, me.id, "CREATE_GROUP", f"name={g.name}")
#     return g

@app.post("/groups", response_model=GroupOut, status_code=201)
def create_group(payload: GroupIn, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = Group(name=payload.name, created_by=me.id)
    db.add(g); db.commit(); db.refresh(g)

    db.add(GroupMember(group_id=g.id, user_id=me.id, is_admin=True))
    db.commit()

    audit(db, g.id, me.id, "CREATE_GROUP", f"name={g.name}")

#-------------i edited here to return email and name -----------
    # return with email populated
    # return {
    #     "id": g.id,
    #     "name": g.name,
    #     "created_by": g.created_by,
    #     "created_by_email": me.email,   # 👈 here
    # }

    return {
    "id": g.id,
    "name": g.name,
    "created_by_email": me.email,
    "created_by_name": getattr(me, "full_name", None) or me.email.split("@")[0],
}
    

#--------------------list groups with creator emails populated --------------------
# @app.get("/groups", response_model=List[GroupOut])
# def list_groups(
#     me: User = Depends(get_current_user),
#     db: Session = Depends(get_db)
# ):
#     group_ids = db.query(GroupMember.group_id).filter(GroupMember.user_id == me.id)
#     audit(db, None, me.id, "LIST_GROUPS", "")
#     return db.query(Group).filter(Group.id.in_(group_ids)).all()

@app.get("/groups", response_model=List[GroupOut])
def list_groups(me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group_ids = db.query(GroupMember.group_id).filter(GroupMember.user_id == me.id)
    audit(db, None, me.id, "LIST_GROUPS", "")
    groups = db.query(Group).filter(Group.id.in_(group_ids)).all()

    # preload all creators in one query
    creator_ids = {g.created_by for g in groups}
    creators = db.query(User).filter(User.id.in_(creator_ids)).all()
    id_to_user = {u.id: u for u in creators}

    out: List[GroupOut] = []
    for g in groups:
        u = id_to_user.get(g.created_by)
        email = u.email if u else None
        name = getattr(u, "full_name", None) or (email.split("@")[0] if email else None)
        out.append(GroupOut(
            id=g.id,
            name=g.name,
            created_by_email=email,
            created_by_name=name,
        ))
    return out


# @app.get("/groups/{group_id}", response_model=GroupOut)
# def get_group(
#     group_id: int,
#     me: User = Depends(get_current_user),
#     db: Session = Depends(get_db)
# ):
#     gm = db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first()
#     if not gm:
#         raise HTTPException(status_code=404, detail="Group not found or access denied")

#     group = db.query(Group).filter_by(id=group_id).first()
#     audit(db, group_id, me.id, "VIEW_GROUP", "")
#     return group

#--------------------get group with creator email populated --------------------
@app.get("/groups/{group_id}", response_model=GroupOut)
def get_group(
    group_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # ensure the requester is a member
    gm = db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first()
    if not gm:
        raise HTTPException(status_code=404, detail="Group not found or access denied")

    # fetch the group; raise if missing
    g = db.get(Group, group_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Group not found")

    audit(db, group_id, me.id, "VIEW_GROUP", "")

    # fetch creator user for friendly fields
    creator = db.get(User, g.created_by)

    created_by_email = creator.email if creator else None
    created_by_name = None
    if creator:
        # prefer a full_name attribute if you have one; otherwise derive from email prefix
        full_name = getattr(creator, "full_name", None)
        if full_name:
            created_by_name = full_name
        elif creator.email:
            created_by_name = creator.email.split("@")[0]

    return GroupOut(
        id=g.id,
        name=g.name,
        created_by_email=created_by_email,
        created_by_name=created_by_name,
    )

@app.put("/groups/{group_id}", response_model=GroupOut)
def update_group(
    group_id: int,
    payload: GroupIn,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ensure_group_admin(db, group_id, me.id)
    g = db.get(Group, group_id)
    if not g:
        raise HTTPException(status_code=404, detail="Not found")

    g.name = payload.name
    db.commit()
    db.refresh(g)

    audit(db, group_id, me.id, "UPDATE_GROUP", f"name={g.name}")
    return g


@app.delete("/groups/{group_id}", status_code=204)
def delete_group(
    group_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ensure_group_admin(db, group_id, me.id)
    g = db.get(Group, group_id)
    if not g:
        raise HTTPException(status_code=404, detail="Not found")

    name = g.name
    db.delete(g)
    db.commit()

    audit(db, group_id, me.id, "DELETE_GROUP", f"group_name={name}")
    return


# ---------- Members ----------
@app.post("/groups/{group_id}/members", status_code=201)
def add_member(
    group_id: int,
    member: MemberIn,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ensure_group_admin(db, group_id, me.id)

    if db.query(GroupMember).filter_by(group_id=group_id, user_id=member.user_id).first():
        raise HTTPException(status_code=400, detail="Already a member")

    db.add(GroupMember(group_id=group_id, user_id=member.user_id, is_admin=member.is_admin))
    db.commit()

    user = db.query(User).filter_by(id=member.user_id).first()
    email = user.email if user else f"User {member.user_id}"

    audit(db, group_id, me.id, "ADD_MEMBER", f"user_email={email}, is_admin={member.is_admin}")
    return {"message": "Member added"}


@app.patch("/groups/{group_id}/members/{user_id}")
def update_member(
    group_id: int,
    user_id: int,
    is_admin: bool = Body(...),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ensure_group_admin(db, group_id, me.id)

    gm = db.query(GroupMember).filter_by(group_id=group_id, user_id=user_id).first()
    if not gm:
        raise HTTPException(status_code=404, detail="Member not found")

    # Prevent demoting the last admin
    if gm.is_admin and not is_admin:
        admin_count = db.query(GroupMember).filter_by(group_id=group_id, is_admin=True).count()
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot demote the last admin")

    gm.is_admin = is_admin
    db.commit()

    user = db.query(User).filter_by(id=user_id).first()
    email = user.email if user else f"User {user_id}"

    audit(db, group_id, me.id, "UPDATE_MEMBER", f"user_email={email}, is_admin={is_admin}")
    return {"message": "Member updated"}


@app.delete("/groups/{group_id}/members/{user_id}")
def remove_member(
    group_id: int,
    user_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ensure_group_admin(db, group_id, me.id)

    gm = db.query(GroupMember).filter_by(group_id=group_id, user_id=user_id).first()
    if not gm:
        raise HTTPException(status_code=404, detail="Member not found")

    # Prevent removing the last admin
    if gm.is_admin:
        admin_count = db.query(GroupMember).filter_by(group_id=group_id, is_admin=True).count()
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot remove the last admin")

    user = db.query(User).filter_by(id=user_id).first()
    email = user.email if user else f"User {user_id}"

    db.delete(gm)
    db.commit()

    audit(db, group_id, me.id, "REMOVE_MEMBER", f"user_email={email}")
    return {"message": "Member removed"}


@app.get("/groups/{group_id}/members")
def list_members(group_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    gm = db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first()
    if not gm:
        raise HTTPException(status_code=404, detail="Group not found or access denied")

    rows = db.query(GroupMember).filter_by(group_id=group_id).all()
    user_ids = [r.user_id for r in rows]
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    id_to_email = {u.id: u.email for u in users}

    return [
        {"email": id_to_email.get(r.user_id, f"User {r.user_id}"), "is_admin": r.is_admin}
        for r in rows
    ]

@app.post("/groups/{group_id}/invite", status_code=201)
def invite_member(
    group_id: int,
    user_id: int = Body(..., embed=True),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_group_admin(db, group_id, me.id)

    # Already member?
    if db.query(GroupMember).filter_by(group_id=group_id, user_id=user_id).first():
        raise HTTPException(status_code=400, detail="Already a member")

    # Already invited?
    existing = db.execute(
        text("SELECT * FROM group_invites WHERE group_id=:gid AND invited_user_id=:uid AND status='pending'"),
        {"gid": group_id, "uid": user_id},
    ).fetchone()
    if existing:
        raise HTTPException(status_code=400, detail="Already invited")

    db.execute(
        text("""
            INSERT INTO group_invites (group_id, invited_user_id, invited_by_id, status, created_at)
            VALUES (:gid, :uid, :by, 'pending', NOW())
        """),
        {"gid": group_id, "uid": user_id, "by": me.id},
    )
    db.commit()

    audit(db, group_id, me.id, "INVITE_MEMBER", f"user_id={user_id}")
    return {"message": "Invitation sent"}


@app.post("/groups/{group_id}/invite/{invite_id}/respond")
def respond_invite(
    group_id: int,
    invite_id: int,
    action: Literal["accept", "reject"] = Body(..., embed=True),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    invite = db.execute(
        text("SELECT * FROM group_invites WHERE id=:iid AND group_id=:gid"),
        {"iid": invite_id, "gid": group_id},
    ).fetchone()

    if not invite:
        raise HTTPException(status_code=404, detail="Invite not found")
    if invite.invited_user_id != me.id:
        raise HTTPException(status_code=403, detail="Not your invitation")
    if invite.status != "pending":
        raise HTTPException(status_code=400, detail=f"Invite already {invite.status}")

    if action == "accept":
        db.add(GroupMember(group_id=group_id, user_id=me.id, is_admin=False))
        new_status = "accepted"
        audit(db, group_id, me.id, "ACCEPT_INVITE", f"invite_id={invite_id}")
    else:
        new_status = "rejected"
        audit(db, group_id, me.id, "REJECT_INVITE", f"invite_id={invite_id}")

    db.execute(
        text("UPDATE group_invites SET status=:st WHERE id=:iid"),
        {"st": new_status, "iid": invite_id},
    )
    db.commit()
    return {"message": f"Invitation {new_status}"}

@app.get("/groups/{group_id}/invites")
def list_invites(
    group_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Only admins can view invites
    ensure_group_admin(db, group_id, me.id)

    rows = db.execute(
        text("""
            SELECT gi.id, gi.invited_user_id, gi.invited_by_id, gi.status, gi.created_at,
                   u1.email AS invited_email, u2.email AS invited_by_email
            FROM group_invites gi
            JOIN users u1 ON gi.invited_user_id = u1.id
            JOIN users u2 ON gi.invited_by_id = u2.id
            WHERE gi.group_id = :gid
            ORDER BY gi.created_at DESC
        """),
        {"gid": group_id},
    ).fetchall()

    return [
        {
            "invite_id": r.id,
            "invited_email": r.invited_email,
            "invited_by": r.invited_by_email,
            "status": r.status,
            "created_at": str(r.created_at),
        }
        for r in rows
    ]

# # ---------- Expenses ----------
# @app.post("/groups/{group_id}/expenses", response_model=ExpenseOut, status_code=201)
# def create_expense(
#     group_id: int,
#     payload: ExpenseIn,
#     me: User = Depends(get_current_user),
#     db: Session = Depends(get_db),
# ):
#     if not db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first():
#         raise HTTPException(status_code=403, detail="Join the group first")

#     exp = Expense(
#         group_id=group_id,
#         description=payload.description,
#         amount=payload.amount,
#         date=payload.date or dt_date.today(),
#         payer_id=payload.payer_id,
#         created_by=me.id,
#     )
#     db.add(exp)
#     db.commit()
#     db.refresh(exp)

#     # Build shares
#     if payload.equal_split:
#         participants = (
#             payload.split_user_ids
#             if payload.split_user_ids is not None
#             else [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
#         )
#         if not participants:
#             raise HTTPException(status_code=400, detail="No participants to split between")
#         n = len(participants)
#         base = _round2(payload.amount / n)
#         share_items = [{"user_id": uid, "share_amount": base} for uid in participants]
#         remainder = _round2(payload.amount - sum(s["share_amount"] for s in share_items))
#         share_items[-1]["share_amount"] = _round2(share_items[-1]["share_amount"] + remainder)
#     else:
#         if not payload.shares:
#             raise HTTPException(status_code=400, detail="Provide shares or set equal_split=true")
#         share_items = [
#             {"user_id": s.user_id, "share_amount": _round2(s.share_amount)} for s in payload.shares
#         ]

#     # Verify shares match total
#     if _round2(sum(s["share_amount"] for s in share_items)) != _round2(payload.amount):
#         raise HTTPException(status_code=400, detail="Shares must sum to total amount")

#     for s in share_items:
#         db.add(ExpenseShare(expense_id=exp.id, user_id=s["user_id"], share_amount=s["share_amount"]))
#     db.commit()

#     audit(db, group_id, me.id, "CREATE_EXPENSE", f"expense_id={exp.id}, amount={exp.amount}")
#     return exp


#----------------------ZL edited the split in the expense----- 23.10.2025----------------------

@app.post("/groups/{group_id}/expenses", response_model=ExpenseDetailOut, status_code=201)
def create_expense(
    group_id: int,
    payload: ExpenseIn,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first():
        raise HTTPException(status_code=403, detail="Join the group first")

    # (optional but recommended) ensure payer is a member
    if not db.query(GroupMember).filter_by(group_id=group_id, user_id=payload.payer_id).first():
        raise HTTPException(status_code=400, detail="Payer must be a member of the group")

    exp = Expense(
        group_id=group_id,
        description=payload.description,
        amount=payload.amount,
        date=payload.date or dt_date.today(),
        payer_id=payload.payer_id,
        created_by=me.id,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)

    # Build shares
    if payload.equal_split:
        participants = (
            payload.split_user_ids
            if payload.split_user_ids is not None
            else [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
        )
        if not participants:
            raise HTTPException(status_code=400, detail="No participants to split between")
        n = len(participants)
        base = _round2(payload.amount / n)
        share_items = [{"user_id": uid, "share_amount": base} for uid in participants]
        remainder = _round2(payload.amount - sum(s["share_amount"] for s in share_items))
        share_items[-1]["share_amount"] = _round2(share_items[-1]["share_amount"] + remainder)
    else:
        if not payload.shares:
            raise HTTPException(status_code=400, detail="Provide shares or set equal_split=true")
        share_items = [
            {"user_id": s.user_id, "share_amount": _round2(s.share_amount)} for s in payload.shares
        ]

    # Verify shares match total
    if _round2(sum(s["share_amount"] for s in share_items)) != _round2(payload.amount):
        raise HTTPException(status_code=400, detail="Shares must sum to total amount")

    # Insert shares
    for s in share_items:
        db.add(ExpenseShare(expense_id=exp.id, user_id=s["user_id"], share_amount=s["share_amount"]))
    db.commit()

    # enrich with emails for response
    user_ids = {s["user_id"] for s in share_items} | {exp.payer_id, exp.created_by}
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    id_to_email = {u.id: u.email for u in users}

    audit(db, group_id, me.id, "CREATE_EXPENSE", f"expense_id={exp.id}, amount={exp.amount}")

    return ExpenseDetailOut(
        id=exp.id,
        description=exp.description,
        amount=exp.amount,
        date=exp.date,
        payer_id=exp.payer_id,
        payer_email=id_to_email.get(exp.payer_id),
        created_by_email=id_to_email.get(exp.created_by),
        shares=[
            ExpenseShareBreakdown(
                user_id=s["user_id"],
                user_email=id_to_email.get(s["user_id"]),
                share_amount=s["share_amount"],
            )
            for s in share_items
        ],
    )


# @app.get("/groups/{group_id}/expenses")
# def list_expenses(group_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
#     if not db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first():
#         raise HTTPException(status_code=403, detail="Access denied")

#     expenses = (
#         db.query(Expense)
#         .filter_by(group_id=group_id)
#         .order_by(Expense.date.desc())
#         .all()
#     )

#     user_ids = {e.payer_id for e in expenses} | {e.created_by for e in expenses}
#     users = db.query(User).filter(User.id.in_(user_ids)).all()
#     id_to_email = {u.id: u.email for u in users}

#     return [
#         {
#             "id": e.id,
#             "description": e.description,
#             "amount": e.amount,
#             "date": e.date,
#             "group_id": e.group_id,
#             "payer_email": id_to_email.get(e.payer_id, f"User {e.payer_id}"),
#             "created_by_email": id_to_email.get(e.created_by, f"User {e.created_by}")
#         }
#         for e in expenses
#     ]

#--------------ZL updated the list the expnese to include created_by_email 23.10.2025----------------


@app.get("/groups/{group_id}/expenses")
def list_expenses(
    group_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    include_shares: bool = Query(False),
):
    if not db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first():
        raise HTTPException(status_code=403, detail="Access denied")

    expenses = (
        db.query(Expense)
        .filter_by(group_id=group_id)
        .order_by(Expense.date.desc(), Expense.id.desc())
        .all()
    )

    # preload user emails for payer/creator
    user_ids = {e.payer_id for e in expenses} | {e.created_by for e in expenses}
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    id_to_email = {u.id: u.email for u in users}

    base = [
        {
            "id": e.id,
            "description": e.description,
            "amount": e.amount,
            "date": e.date,
            "group_id": e.group_id,
            "payer_email": id_to_email.get(e.payer_id, f"User {e.payer_id}"),
            "created_by_email": id_to_email.get(e.created_by, f"User {e.created_by}")
        }
        for e in expenses
    ]

    if not include_shares:
        return base

    # if include_shares=true, fetch all shares for these expenses in one go
    exp_ids = [e.id for e in expenses]
    shares = (
        db.query(ExpenseShare.expense_id, ExpenseShare.user_id, ExpenseShare.share_amount, User.email)
          .join(User, User.id == ExpenseShare.user_id)
          .filter(ExpenseShare.expense_id.in_(exp_ids))
          .all()
    )
    by_exp = {}
    for exp_id, user_id, amt, email in shares:
        by_exp.setdefault(exp_id, []).append({
            "user_id": user_id,
            "user_email": email,
            "share_amount": _round2(amt),
        })

    # attach shares
    for row in base:
        row["shares"] = by_exp.get(row["id"], [])

    return base


# @app.put("/groups/{group_id}/expenses/{expense_id}", response_model=ExpenseOut)
# def update_expense(
#     group_id: int,
#     expense_id: int,
#     payload: ExpenseIn,
#     me: User = Depends(get_current_user),
#     db: Session = Depends(get_db),
# ):
#     ensure_group_admin(db, group_id, me.id)

#     exp = db.get(Expense, expense_id)
#     if not exp or exp.group_id != group_id:
#         raise HTTPException(status_code=404, detail="Expense not found")

#     exp.description = payload.description
#     exp.amount = payload.amount
#     exp.date = payload.date or dt_date.today()
#     exp.payer_id = payload.payer_id

#     # Rebuild shares
#     db.query(ExpenseShare).filter_by(expense_id=expense_id).delete(synchronize_session=False)

#     if payload.equal_split:
#         participants = (
#             payload.split_user_ids
#             if payload.split_user_ids is not None
#             else [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
#         )
#         if not participants:
#             raise HTTPException(status_code=400, detail="No participants to split between")
#         n = len(participants)
#         base = _round2(payload.amount / n)
#         share_items = [{"user_id": uid, "share_amount": base} for uid in participants]
#         remainder = _round2(payload.amount - sum(s["share_amount"] for s in share_items))
#         share_items[-1]["share_amount"] = _round2(share_items[-1]["share_amount"] + remainder)
#     else:
#         if not payload.shares:
#             raise HTTPException(status_code=400, detail="Provide shares or set equal_split=true")
#         share_items = [
#             {"user_id": s.user_id, "share_amount": _round2(s.share_amount)}
#             for s in payload.shares
#         ]

#     if _round2(sum(s["share_amount"] for s in share_items)) != _round2(payload.amount):
#         raise HTTPException(status_code=400, detail="Shares must sum to total amount")

#     for s in share_items:
#         db.add(ExpenseShare(expense_id=expense_id, user_id=s["user_id"], share_amount=s["share_amount"]))
#     db.commit()
#     db.refresh(exp)

#     audit(db, group_id, me.id, "UPDATE_EXPENSE", f"expense_id={exp.id}")
#     return exp

# @app.put("/groups/{group_id}/expenses/{expense_id}", response_model=ExpenseOut)
# def update_expense(
#     group_id: int,
#     expense_id: int,
#     payload: ExpenseIn,
#     me: User = Depends(get_current_user),
#     db: Session = Depends(get_db),
# ):
#     ensure_group_admin(db, group_id, me.id)

#     exp = db.get(Expense, expense_id)
#     if not exp or exp.group_id != group_id:
#         raise HTTPException(status_code=404, detail="Expense not found")

#     # update core fields
#     exp.description = payload.description
#     exp.amount = payload.amount
#     exp.date = payload.date or dt_date.today()
#     exp.payer_id = payload.payer_id

#     # 🔹 Rebuild shares: remove old shares BEFORE inserting new ones
#     db.query(ExpenseShare).filter_by(expense_id=expense_id).delete(synchronize_session=False)

#     # build new shares
#     if payload.equal_split:
#         participants = (
#             payload.split_user_ids
#             if payload.split_user_ids is not None
#             else [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
#         )
#         if not participants:
#             raise HTTPException(status_code=400, detail="No participants to split between")
#         n = len(participants)
#         base = _round2(payload.amount / n)
#         share_items = [{"user_id": uid, "share_amount": base} for uid in participants]
#         remainder = _round2(payload.amount - sum(s["share_amount"] for s in share_items))
#         share_items[-1]["share_amount"] = _round2(share_items[-1]["share_amount"] + remainder)
#     else:
#         if not payload.shares:
#             raise HTTPException(status_code=400, detail="Provide shares or set equal_split=true")
#         share_items = [
#             {"user_id": s.user_id, "share_amount": _round2(s.share_amount)}
#             for s in payload.shares
#         ]

#     # validate total
#     if _round2(sum(s["share_amount"] for s in share_items)) != _round2(payload.amount):
#         raise HTTPException(status_code=400, detail="Shares must sum to total amount")

#     # insert new shares
#     for s in share_items:
#         db.add(ExpenseShare(expense_id=expense_id, user_id=s["user_id"], share_amount=s["share_amount"]))

#     db.commit()
#     db.refresh(exp)

#     audit(db, group_id, me.id, "UPDATE_EXPENSE", f"expense_id={exp.id}")
#     return exp

#----------------------ZL edited the update expense to return detailed shares info 23.10.2025----------------------

@app.put("/groups/{group_id}/expenses/{expense_id}", response_model=ExpenseDetailOut)
def update_expense(
    group_id: int,
    expense_id: int,
    payload: ExpenseIn,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_group_admin(db, group_id, me.id)

    exp = db.get(Expense, expense_id)
    if not exp or exp.group_id != group_id:
        raise HTTPException(status_code=404, detail="Expense not found")

    exp.description = payload.description
    exp.amount = payload.amount
    exp.date = payload.date or dt_date.today()
    exp.payer_id = payload.payer_id

    # Rebuild shares
    db.query(ExpenseShare).filter_by(expense_id=expense_id).delete(synchronize_session=False)

    if payload.equal_split:
        participants = (
            payload.split_user_ids
            if payload.split_user_ids is not None
            else [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
        )
        if not participants:
            raise HTTPException(status_code=400, detail="No participants to split between")
        n = len(participants)
        base = _round2(payload.amount / n)
        share_items = [{"user_id": uid, "share_amount": base} for uid in participants]
        remainder = _round2(payload.amount - sum(s["share_amount"] for s in share_items))
        share_items[-1]["share_amount"] = _round2(share_items[-1]["share_amount"] + remainder)
    else:
        if not payload.shares:
            raise HTTPException(status_code=400, detail="Provide shares or set equal_split=true")
        share_items = [
            {"user_id": s.user_id, "share_amount": _round2(s.share_amount)}
            for s in payload.shares
        ]

    if _round2(sum(s["share_amount"] for s in share_items)) != _round2(payload.amount):
        raise HTTPException(status_code=400, detail="Shares must sum to total amount")

    for s in share_items:
        db.add(ExpenseShare(expense_id=expense_id, user_id=s["user_id"], share_amount=s["share_amount"]))
    db.commit()
    db.refresh(exp)

    # include emails in response
    user_ids = {s["user_id"] for s in share_items} | {exp.payer_id, exp.created_by}
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    id_to_email = {u.id: u.email for u in users}

    audit(db, group_id, me.id, "UPDATE_EXPENSE", f"expense_id={exp.id}")

    return ExpenseDetailOut(
        id=exp.id,
        description=exp.description,
        amount=exp.amount,
        date=exp.date,
        payer_id=exp.payer_id,
        payer_email=id_to_email.get(exp.payer_id),
        created_by_email=id_to_email.get(exp.created_by),
        shares=[
            ExpenseShareBreakdown(
                user_id=s["user_id"],
                user_email=id_to_email.get(s["user_id"]),
                share_amount=s["share_amount"],
            )
            for s in share_items
        ],
    )


@app.delete("/groups/{group_id}/expenses/{expense_id}")
def delete_expense(
    group_id: int,
    expense_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ensure_group_admin(db, group_id, me.id)

    exp = db.get(Expense, expense_id)
    if not exp or exp.group_id != group_id:
        raise HTTPException(status_code=404, detail="Expense not found")

    db.delete(exp)
    db.commit()

    audit(db, group_id, me.id, "DELETE_EXPENSE", f"expense_id={expense_id}")
    return {"message": "Deleted"}


# ---------- Recurring ----------
@app.post("/groups/{group_id}/recurring", status_code=201)
def create_recurring(
    group_id: int,
    payload: RecurringIn,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_group_admin(db, group_id, me.id)

    r = RecurringExpense(
        group_id=group_id,
        description=payload.description,
        amount=payload.amount,
        payer_id=payload.payer_id,
        frequency=payload.frequency,
        active=payload.active,
        created_by=me.id,  # IMPORTANT: model requires this
    )
    db.add(r)
    db.commit()
    db.refresh(r)

    audit(db, group_id, me.id, "CREATE_RECURRING", f"id={r.id}")
    return {
        "id": r.id,
        "description": r.description,
        "amount": r.amount,
        "frequency": r.frequency,
        "active": r.active,
        "payer_id": r.payer_id,
    }


@app.post("/groups/{group_id}/recurring/{rid}/run", response_model=ExpenseOut, status_code=201)
def run_recurring(group_id: int, rid: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ensure_group_admin(db, group_id, me.id)

    r = db.get(RecurringExpense, rid)
    if not r or r.group_id != group_id:
        raise HTTPException(status_code=404, detail="Not found")
    if not r.active:
        raise HTTPException(status_code=400, detail="Recurring is inactive")

    exp = Expense(
        group_id=group_id,
        description=r.description,
        amount=r.amount,
        date=dt_date.today(),
        payer_id=r.payer_id,
        created_by=me.id,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)

    members = [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
    if not members:
        raise HTTPException(status_code=400, detail="No members to split between")

    n = len(members)
    base = _round2(r.amount / n)
    shares = [{"user_id": uid, "share_amount": base} for uid in members]
    #remainder = _round2(r.amount - sum(s["share_amount"] for s in shares))
    remainder = _round2(_dec(r.amount) - sum(_dec(s["share_amount"]) for s in shares))
    shares[-1]["share_amount"] = _round2(shares[-1]["share_amount"] + remainder)

    for s in shares:
        db.add(ExpenseShare(expense_id=exp.id, user_id=s["user_id"], share_amount=s["share_amount"]))
    db.commit()

    audit(db, group_id, me.id, "RUN_RECURRING", f"recurring_id={rid}, expense_id={exp.id}")
    return exp


@app.get("/groups/{group_id}/recurring")
def list_recurring(group_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ensure_group_admin(db, group_id, me.id)
    rows = db.query(RecurringExpense).filter_by(group_id=group_id).all()
    return [
        {
            "id": r.id,
            "description": r.description,
            "amount": r.amount,
            "frequency": r.frequency,
            "active": r.active,
            "payer_id": r.payer_id
        }
        for r in rows
    ]


@app.patch("/groups/{group_id}/recurring/{rid}")
def update_recurring(
    group_id: int,
    rid: int,
    payload: RecurringIn,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ensure_group_admin(db, group_id, me.id)

    r = db.get(RecurringExpense, rid)
    if not r or r.group_id != group_id:
        raise HTTPException(status_code=404, detail="Not found")

    r.description = payload.description
    r.amount = payload.amount
    r.payer_id = payload.payer_id
    r.frequency = payload.frequency
    r.active = payload.active

    db.commit()
    audit(db, group_id, me.id, "UPDATE_RECURRING", f"id={rid}")
    return {"message": "Updated"}


@app.delete("/groups/{group_id}/recurring/{rid}")
def delete_recurring(group_id: int, rid: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ensure_group_admin(db, group_id, me.id)
    r = db.get(RecurringExpense, rid)
    if not r or r.group_id != group_id:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(r)
    db.commit()
    audit(db, group_id, me.id, "DELETE_RECURRING", f"id={rid}")
    return {"message": "Deleted"}


# ---------- Audit Trail ----------
@app.get("/groups/{group_id}/audit")
def audit_trail(group_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ensure_group_admin(db, group_id, me.id)

    logs = db.query(AuditLog).filter_by(group_id=group_id).order_by(AuditLog.created_at.desc()).all()
    actor_ids = {log.actor_id for log in logs}
    users = db.query(User).filter(User.id.in_(actor_ids)).all()
    id_to_email = {u.id: u.email for u in users}

    return [
        {
            "when": log.created_at,
            "actor": id_to_email.get(log.actor_id, f"User {log.actor_id}"),
            "action": log.action,
            "details": log.details
        }
        for log in logs
    ]


# # ---------- Balances ----------
# @app.get("/groups/{group_id}/balances")
# def balances(group_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
#     # must be member
#     if not db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first():
#         raise HTTPException(status_code=403, detail="Access denied")

#     # credits: payer paid the full amount
#     credits: Dict[int, float] = {}
#     for exp in db.query(Expense).filter_by(group_id=group_id).all():
#         credits[exp.payer_id] = _round2(credits.get(exp.payer_id, 0.0) + exp.amount)

#     # debits: each member owes their share
#     debits: Dict[int, float] = {}
#     for share_user_id, amount in (
#         db.query(ExpenseShare.user_id, ExpenseShare.share_amount)
#           .join(Expense)
#           .filter(Expense.group_id == group_id)
#           .all()
#     ):
#         debits[share_user_id] = _round2(debits.get(share_user_id, 0.0) + amount)

#     # net = credit - debit
#     member_ids = [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
#     nets = {uid: _round2(credits.get(uid, 0.0) - debits.get(uid, 0.0)) for uid in member_ids}

#     # fetch emails
#     users = db.query(User).filter(User.id.in_(member_ids)).all()
#     id_to_email = {u.id: u.email for u in users}

#     # return with email keys
#     return {id_to_email[uid]: nets[uid] for uid in member_ids}


#-------------edit balance to see the details-----------debugged-----------

@app.get("/groups/{group_id}/balances")
def balances(group_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # must be member
    if not db.query(GroupMember).filter_by(group_id=group_id, user_id=me.id).first():
        raise HTTPException(status_code=403, detail="Access denied")

    # credits: payer paid the full amount
    from collections import defaultdict
    credits: Dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for exp in db.query(Expense).filter_by(group_id=group_id).all():
        credits[exp.payer_id] += _dec(exp.amount)

    # debits: each member owes their share (explicit join for safety)
    debits: Dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for share_user_id, amount in (
        db.query(ExpenseShare.user_id, ExpenseShare.share_amount)
          .join(Expense, ExpenseShare.expense_id == Expense.id)
          .filter(Expense.group_id == group_id)
          .all()
    ):
        debits[share_user_id] += _dec(amount)

    # net = credit - debit
    member_ids = [m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id).all()]
    nets: Dict[int, Decimal] = {
        uid: credits.get(uid, Decimal("0.00")) - debits.get(uid, Decimal("0.00"))
        for uid in member_ids
    }

    # fetch emails
    users = db.query(User).filter(User.id.in_(member_ids)).all()
    id_to_email = {u.id: u.email for u in users}

    # round HALF_UP to 2dp for output
    def _q2(d: Decimal) -> float:
        return float(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    return {id_to_email[uid]: _q2(nets[uid]) for uid in member_ids}

# ---------- Background Scheduler for Recurring Expenses ----------
from apscheduler.schedulers.background import BackgroundScheduler

def check_and_create_recurring_expenses():
    with Session(engine) as db:
        today = dt_date.today()
        recs = db.query(RecurringExpense).filter_by(active=True).all()

        for r in recs:
            last_exp = (
                db.query(Expense)
                .filter(
                    Expense.group_id == r.group_id,
                    Expense.description == r.description,
                    Expense.payer_id == r.payer_id,
                )
                .order_by(Expense.date.desc())
                .first()
            )

            should_run = False
            if not last_exp:
                should_run = True
            elif r.frequency == "monthly" and (today.month != last_exp.date.month or today.year != last_exp.date.year):
                should_run = True
            elif r.frequency == "weekly" and (today - last_exp.date).days >= 7:
                should_run = True
            elif r.frequency == "yearly" and today.year != last_exp.date.year:
                should_run = True

            if should_run:
                exp = Expense(
                    group_id=r.group_id,
                    description=r.description,
                    amount=r.amount,
                    date=today,
                    payer_id=r.payer_id,
                    created_by=r.created_by,
                )
                db.add(exp)
                db.commit()
                db.refresh(exp)

                members = [m.user_id for m in db.query(GroupMember).filter_by(group_id=r.group_id).all()]
                if not members:
                    continue

                n = len(members)
                base = _round2(r.amount / n)
                shares = [{"user_id": uid, "share_amount": base} for uid in members]
                #remainder = _round2(r.amount - sum(s["share_amount"] for s in shares))
                remainder = _round2(_dec(r.amount) - sum(_dec(s["share_amount"]) for s in shares))
                shares[-1]["share_amount"] += remainder
                for s in shares:
                    db.add(ExpenseShare(expense_id=exp.id, user_id=s["user_id"], share_amount=s["share_amount"]))
                db.commit()

                audit(db, r.group_id, r.created_by, "AUTO_RECURRING", f"recurring_id={r.id}, expense_id={exp.id}")

scheduler = BackgroundScheduler()
scheduler.add_job(check_and_create_recurring_expenses, "interval", hours=24)
scheduler.start()

# ---------- Health ----------
@app.get("/health")
def health():
    return {"status": "ok"}
