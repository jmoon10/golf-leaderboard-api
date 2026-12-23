from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Golf Leaderboard API")

# placeholder data
scores = [
    {"player": "Scottie Scheffler", "to_par": -8, "thru": 18},
    {"player": "Rory McIlroy", "to_par": -6, "thru": 18},
    {"player": "Jon Rahm", "to_par": -10, "thru": 15},
]

# rulebook for incoming score data
class ScoreCreate(BaseModel):
    player: str = Field(min_length=1, max_length=60)
    to_par: int = Field(ge=-50, le=100)
    thru: int = Field(ge=0, le=18)

@app.get("/")
def root():
    return {"message": "Golf Leaderboard API is MOGGING"}

@app.get("/leaderboard")
def get_leaderboard():
    return sorted(scores, key=lambda row: row["to_par"]) # orders by "to_par"

@app.post("/scores", status_code=201)
def add_score(new_score: ScoreCreate):
    score_dict = new_score.model_dump()
    scores.append(score_dict)
    return score_dict