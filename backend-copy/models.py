# models.py
from datetime import datetime, date
from sqlalchemy import (
    Integer, String, DateTime, ForeignKey, Float, Boolean, Date,
    UniqueConstraint, Text, func, Numeric
)
from sqlalchemy.orm import relationship, Mapped, mapped_column
from database import Base
from sqlalchemy import Column, Integer, ForeignKey, Enum, DateTime

from database import Base  # assuming you already have this for Base class

# NOTE:
# - Money columns use DECIMAL via Numeric(12, 2) to avoid float rounding errors.
# - AuditLog.group_id is nullable so LOGIN/SIGNUP can be logged without a group.
# - created_at uses server_default=func.now() for MySQL-side timestamps.
# - Ensure your routes set created_by for Expense and RecurringExpense.

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    groups = relationship("GroupMember", back_populates="user", cascade="all,delete")

class GroupInvite(Base):
    __tablename__ = "group_invites"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("groups.id"), nullable=False)
    invited_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    invited_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(Enum("pending", "accepted", "rejected", name="invite_status"), default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)

class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    members = relationship("GroupMember", back_populates="group", cascade="all,delete")
    expenses = relationship("Expense", back_populates="group", cascade="all,delete")
    audits = relationship("AuditLog", back_populates="group", cascade="all,delete")


class GroupMember(Base):
    __tablename__ = "group_members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), index=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    group = relationship("Group", back_populates="members")
    user = relationship("User", back_populates="groups")

    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_user"),)


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)  # DECIMAL
    date: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    payer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    group = relationship("Group", back_populates="expenses")
    shares = relationship("ExpenseShare", back_populates="expense", cascade="all,delete")


class ExpenseShare(Base):
    __tablename__ = "expense_shares"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    expense_id: Mapped[int] = mapped_column(ForeignKey("expenses.id"), index=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    # amount user owes (positive value)
    share_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)  # DECIMAL

    expense = relationship("Expense", back_populates="shares")

    __table_args__ = (
        UniqueConstraint("expense_id", "user_id", name="uq_expense_user_share"),
    )


class RecurringExpense(Base):
    __tablename__ = "recurring_expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)  # DECIMAL
    payer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    frequency: Mapped[str] = mapped_column(String(32), default="monthly", nullable=False)  # weekly/monthly/yearly
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Nullable to allow global (non-group) events like LOGIN/SIGNUP
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("groups.id"), index=True, nullable=True
    )
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)  # e.g., CREATE_EXPENSE, UPDATE_MEMBER
    details: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    group = relationship("Group", back_populates="audits")
