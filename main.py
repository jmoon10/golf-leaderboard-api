from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from database import get_db
from leaderboard import LeaderboardResponse, get_tournament_leaderboard
from models import Tournament

app = FastAPI(title="Golf Leaderboard API")

@app.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}

@app.get("/tournaments")
def list_tournaments(db: Session = Depends(get_db)):
    tournaments = db.scalars(select(Tournament).order_by(Tournament.start_date.desc())).all()
    return [
        {
            "id": t.id,
            "name": t.name,
            "course_name": t.course_name,
            "start_date": t.start_date,
            "end_date": t.end_date,
            "total_rounds": t.total_rounds,
            "status": t.status,
        }
        for t in tournaments
    ]

@app.get(
    "/tournaments/{tournament_id}/leaderboard",
    response_model=LeaderboardResponse,
)
def read_leaderboard(
    tournament_id: int,
    round_number: int | None = Query(default=None, alias="round", ge=1, le=4),
    status: Literal["active", "cut", "withdrawn"] | None = Query(default=None),
    search: str | None = Query(default=None, min_length=1, max_length=60),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    tournament = db.get(Tournament, tournament_id)
    if tournament is None:
        raise HTTPException(
            status_code=404, detail=f"Tournament {tournament_id} not found"
        )

    return get_tournament_leaderboard(
        db,
        tournament,
        round_number=round_number,
        status_filter=status,
        search=search,
        limit=limit,
        offset=offset,
    )

# placeholder data
scores = [
    {"id": 1, "player": "Scottie Scheffler", "to_par": -8, "thru": 18},
    {"id": 2, "player": "Rory McIlroy", "to_par": -6, "thru": 18},
    {"id": 3, "player": "Jon Rahm", "to_par": -10, "thru": 15},
]
next_id = 4

# rulebook for incoming score data
class ScoreCreate(BaseModel):
    player: str = Field(min_length=1, max_length=60)
    to_par: int = Field(ge=-50, le=100)
    thru: int = Field(ge=0, le=18)

# All fields optional so PATCH can update just one or two values
class ScoreUpdate(BaseModel):
    player: str | None = Field(default=None, min_length=1, max_length=60)
    to_par: int | None = Field(default=None, ge=-50, le=100)
    thru: int | None = Field(default=None, ge=0, le=18)

@app.get("/")
def root():
    return {"message": "Golf Leaderboard API is MOGGING"}

@app.get("/leaderboard")
def get_leaderboard():
    return sorted(scores, key=lambda row: row["to_par"]) # orders by "to_par"

@app.get("/scores/{score_id}")
def get_score(score_id: int):
    for score in scores:
        if score["id"] == score_id:
            return score
    raise HTTPException(status_code=404, detail=f"Score {score_id} not found")

@app.post("/scores", status_code=201)
def add_score(new_score: ScoreCreate):
    global next_id
    score_dict = {"id": next_id, **new_score.model_dump()}
    next_id += 1
    scores.append(score_dict)
    return score_dict

@app.patch("/scores/{score_id}")
def update_score(score_id: int, score_update: ScoreUpdate):
    updates = score_update.model_dump(exclude_unset=True, exclude_none=True)
    for score in scores:
        if score["id"] == score_id:
            score.update(updates)
            return score
    raise HTTPException(status_code=404, detail=f"Score {score_id} not found")

@app.delete("/scores/{score_id}", status_code=204)
def delete_score(score_id: int):
    for index, score in enumerate(scores):
        if score["id"] == score_id:
            scores.pop(index)
            return
    raise HTTPException(status_code=404, detail=f"Score {score_id} not found")