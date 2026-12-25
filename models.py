from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(
        String(20), default="organizer", server_default="organizer"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Tournament(Base):
    __tablename__ = "tournaments"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_tournaments_dates"),
        CheckConstraint("total_rounds BETWEEN 1 AND 4", name="ck_tournaments_rounds"),
        CheckConstraint(
            "status IN ('draft', 'active', 'completed')",
            name="ck_tournaments_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    course_name: Mapped[str] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    total_rounds: Mapped[int] = mapped_column(default=4, server_default="4")
    status: Mapped[str] = mapped_column(
        String(20), default="draft", server_default="draft"
    )


class CourseHole(Base):
    __tablename__ = "course_holes"
    __table_args__ = (
        UniqueConstraint(
            "tournament_id", "hole_number", name="uq_course_holes_tournament_hole"
        ),
        CheckConstraint("hole_number BETWEEN 1 AND 18", name="ck_course_holes_number"),
        CheckConstraint("par BETWEEN 3 AND 5", name="ck_course_holes_par"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), index=True
    )
    hole_number: Mapped[int]
    par: Mapped[int]


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    full_name: Mapped[str] = mapped_column(String(100))
    country_code: Mapped[str | None] = mapped_column(String(3), nullable=True)


class TournamentEntry(Base):
    __tablename__ = "tournament_entries"
    __table_args__ = (
        UniqueConstraint(
            "tournament_id", "player_id", name="uq_entries_tournament_player"
        ),
        CheckConstraint(
            "status IN ('active', 'cut', 'withdrawn')",
            name="ck_entries_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), index=True
    )
    player_id: Mapped[int] = mapped_column(
        ForeignKey("players.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active"
    )


class HoleScore(Base):
    __tablename__ = "hole_scores"
    __table_args__ = (
        UniqueConstraint(
            "entry_id",
            "round_number",
            "hole_number",
            name="uq_scores_entry_round_hole",
        ),
        CheckConstraint("round_number BETWEEN 1 AND 4", name="ck_scores_round"),
        CheckConstraint("hole_number BETWEEN 1 AND 18", name="ck_scores_hole"),
        CheckConstraint("strokes BETWEEN 1 AND 15", name="ck_scores_strokes"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_entries.id", ondelete="CASCADE"), index=True
    )
    round_number: Mapped[int]
    hole_number: Mapped[int]
    strokes: Mapped[int]
