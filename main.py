from fastapi import FastAPI

app = FastAPI(title="Golf Leaderboard API")

# placeholder data
scores = [
    {"player": "Scottie Scheffler", "to_par": -8, "thru": 18},
    {"player": "Rory McIlroy", "to_par": -6, "thru": 18},
    {"player": "Jon Rahm", "to_par": -10, "thru": 15},
]

@app.get("/")
def root():
    return {"message": "Golf Leaderboard API is MOGGING"}

@app.get("/leaderboard")
def get_leaderboard():
    return sorted(scores, key=lambda row: row["to_par"])