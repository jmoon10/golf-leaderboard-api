from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import get_db

app = FastAPI(title="Golf Leaderboard API")

@app.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}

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