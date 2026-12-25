from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config import get_settings
from database import get_db
from leaderboard import LeaderboardResponse, get_tournament_leaderboard
from models import (
    CourseHole,
    HoleScore,
    Player,
    Tournament,
    TournamentEntry,
    User,
)
from schemas import (
    EntryCreate,
    EntryResponse,
    PlayerCreate,
    PlayerResponse,
    ScoreBatchCreate,
    TokenResponse,
    TournamentCreate,
    TournamentResponse,
    TournamentUpdate,
    UserCreate,
    UserResponse,
)
from security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)

settings = get_settings()
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="Golf Leaderboard API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


def get_owned_tournament(
    tournament_id: int,
    current_user: User,
    db: Session,
) -> Tournament:
    tournament = db.get(Tournament, tournament_id)
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tournament {tournament_id} not found",
        )
    if tournament.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to modify this tournament",
        )
    return tournament


# --- Health ---
@app.get("/")
def root():
    return {"message": "Golf Leaderboard API is running!"}


@app.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


# --- Auth & Users ---
@app.post("/auth/register", response_model=UserResponse, status_code=201)
@limiter.limit("10/minute")
def register(request: Request, payload: UserCreate, db: Session = Depends(get_db)):
    normalized_email = payload.email.lower().strip()
    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role="organizer",  # Always set server-side, never from client input
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that email already exists",
        )
    db.refresh(user)
    return user


@app.post("/auth/login", response_model=TokenResponse)
@limiter.limit("10/minute")
def login(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Session = Depends(get_db),
):
    normalized_email = form_data.username.lower().strip()
    user = db.scalar(select(User).where(User.email == normalized_email))
    is_valid = verify_password(
        form_data.password,
        user.password_hash if user is not None else None,
    )
    if user is None or not is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=create_access_token(user.id))


@app.get("/users/me", response_model=UserResponse)
def read_me(current_user: Annotated[User, Depends(get_current_user)]):
    return current_user


# --- Public Reads ---
@app.get("/tournaments", response_model=list[TournamentResponse])
def list_tournaments(db: Session = Depends(get_db)):
    return db.scalars(select(Tournament).order_by(Tournament.start_date.desc())).all()


@app.get(
    "/tournaments/{tournament_id}/leaderboard",
    response_model=LeaderboardResponse,
)
@limiter.limit("60/minute")
def read_leaderboard(
    request: Request,
    tournament_id: int,
    round_number: int | None = Query(default=None, alias="round", ge=1, le=4),
    status_filter: Literal["active", "cut", "withdrawn"] | None = Query(
        default=None, alias="status"
    ),
    search: str | None = Query(default=None, min_length=1, max_length=60),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    tournament = db.get(Tournament, tournament_id)
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tournament {tournament_id} not found",
        )
    return get_tournament_leaderboard(
        db,
        tournament,
        round_number=round_number,
        status_filter=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )


# --- Protected Writes (Owner Only) ---
@app.post("/tournaments", response_model=TournamentResponse, status_code=201)
def create_tournament(
    payload: TournamentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
):
    tournament = Tournament(
        owner_id=current_user.id,
        name=payload.name,
        course_name=payload.course_name,
        start_date=payload.start_date,
        end_date=payload.end_date,
        total_rounds=payload.total_rounds,
        status="draft",
    )
    db.add(tournament)
    db.flush()

    db.add_all(
        [
            CourseHole(
                tournament_id=tournament.id,
                hole_number=hole.hole_number,
                par=hole.par,
            )
            for hole in payload.holes
        ]
    )
    db.commit()
    db.refresh(tournament)
    return tournament


@app.patch("/tournaments/{tournament_id}", response_model=TournamentResponse)
def update_tournament(
    tournament_id: int,
    payload: TournamentUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
):
    tournament = get_owned_tournament(tournament_id, current_user, db)
    if tournament.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Completed tournaments cannot be modified",
        )

    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not updates:
        return tournament

    new_start = updates.get("start_date", tournament.start_date)
    new_end = updates.get("end_date", tournament.end_date)
    if new_end < new_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="end_date must be on or after start_date",
        )

    for field, value in updates.items():
        setattr(tournament, field, value)

    db.commit()
    db.refresh(tournament)
    return tournament


@app.post("/players", response_model=PlayerResponse, status_code=201)
def create_player(
    payload: PlayerCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
):
    player = Player(
        owner_id=current_user.id,
        full_name=payload.full_name,
        country_code=payload.country_code,
    )
    db.add(player)
    db.commit()
    db.refresh(player)
    return player


@app.get("/players", response_model=list[PlayerResponse])
def list_my_players(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Player)
        .where(Player.owner_id == current_user.id)
        .order_by(Player.full_name.asc())
    ).all()


@app.post(
    "/tournaments/{tournament_id}/entries",
    response_model=EntryResponse,
    status_code=201,
)
def add_tournament_entry(
    tournament_id: int,
    payload: EntryCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
):
    tournament = get_owned_tournament(tournament_id, current_user, db)
    if tournament.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot add players to a completed tournament",
        )

    player = db.get(Player, payload.player_id)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Player {payload.player_id} not found",
        )
    if player.owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only enter players you own",
        )

    entry = TournamentEntry(
        tournament_id=tournament.id,
        player_id=player.id,
        status=payload.status,
    )
    db.add(entry)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Player is already entered in this tournament",
        )
    db.refresh(entry)
    return entry


@app.post("/tournaments/{tournament_id}/scores")
def submit_scores(
    tournament_id: int,
    payload: ScoreBatchCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
):
    tournament = get_owned_tournament(tournament_id, current_user, db)
    if tournament.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify scores for a completed tournament",
        )
    if payload.round_number > tournament.total_rounds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Round {payload.round_number} exceeds tournament "
                f"total_rounds ({tournament.total_rounds})"
            ),
        )

    entry = db.scalar(
        select(TournamentEntry).where(
            TournamentEntry.tournament_id == tournament.id,
            TournamentEntry.player_id == payload.player_id,
        )
    )
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Player {payload.player_id} is not entered in tournament {tournament.id}",
        )

    rows = [
        {
            "entry_id": entry.id,
            "round_number": payload.round_number,
            "hole_number": hole.hole_number,
            "strokes": hole.strokes,
        }
        for hole in payload.holes
    ]

    stmt = pg_insert(HoleScore).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["entry_id", "round_number", "hole_number"],
        set_={"strokes": stmt.excluded.strokes},
    )
    db.execute(stmt)
    db.commit()

    return {
        "tournament_id": tournament.id,
        "player_id": payload.player_id,
        "round_number": payload.round_number,
        "holes_saved": len(rows),
    }
