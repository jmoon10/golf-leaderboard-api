from datetime import date

from sqlalchemy import select

from database import SessionLocal
from models import CourseHole, HoleScore, Player, Tournament, TournamentEntry, User

TOURNAMENT_NAME = "Pinehurst Open"

# Standard Par 72 layout: Front 9 = 36, Back 9 = 36
COURSE_PARS = [
    4,
    5,
    4,
    3,
    4,
    3,
    4,
    5,
    4,
    4,
    4,
    3,
    5,
    4,
    5,
    3,
    4,
    4,
]


def make_round_scores(
    entry_id: int, round_number: int, to_par: int, holes: int = 18
) -> list[HoleScore]:
    """Build hole-by-hole strokes matching the exact target to_par."""
    offsets = [0] * holes
    step = -1 if to_par < 0 else 1
    for i in range(abs(to_par)):
        offsets[i % holes] += step

    return [
        HoleScore(
            entry_id=entry_id,
            round_number=round_number,
            hole_number=hole_idx + 1,
            strokes=COURSE_PARS[hole_idx] + offsets[hole_idx],
        )
        for hole_idx in range(holes)
    ]


def seed() -> None:
    with SessionLocal() as db:
        existing = db.scalar(
            select(Tournament).where(Tournament.name == TOURNAMENT_NAME)
        )
        if existing is not None:
            print(f"Already seeded! Tournament '{existing.name}' has id={existing.id}")
            return

        # Placeholder organizer until step #8 wires up real Argon2 auth
        organizer = db.scalar(select(User).where(User.email == "demo@golfapi.dev"))
        if organizer is None:
            organizer = User(
                email="demo@golfapi.dev",
                password_hash="seed_placeholder_not_for_login",
                role="organizer",
            )
            db.add(organizer)
            db.flush()

        tournament = Tournament(
            owner_id=organizer.id,
            name=TOURNAMENT_NAME,
            course_name="Pinehurst No. 2",
            start_date=date(2026, 6, 18),
            end_date=date(2026, 6, 21),
            total_rounds=4,
            status="active",
        )
        db.add(tournament)
        db.flush()

        db.add_all(
            [
                CourseHole(
                    tournament_id=tournament.id,
                    hole_number=idx + 1,
                    par=par,
                )
                for idx, par in enumerate(COURSE_PARS)
            ]
        )

        # (full_name, country_code, status, [(round_num, to_par, holes_played), ...])
        sample_field = [
            ("Scottie Scheffler", "USA", "active", [(1, -4, 18), (2, -2, 18)]),
            ("Rory McIlroy", "NIR", "active", [(1, -3, 18), (2, -3, 15)]),
            ("Jon Rahm", "ESP", "active", [(1, -2, 18), (2, -2, 18)]),
            ("Collin Morikawa", "USA", "active", [(1, 0, 18), (2, 0, 18)]),
            ("Viktor Hovland", "NOR", "active", [(1, 1, 18), (2, 1, 18)]),
            ("Tommy Fleetwood", "ENG", "cut", [(1, 5, 18)]),
            ("Xander Schauffele", "USA", "withdrawn", [(1, -5, 9)]),
        ]

        for full_name, country_code, status, rounds in sample_field:
            player = Player(
                owner_id=organizer.id,
                full_name=full_name,
                country_code=country_code,
            )
            db.add(player)
            db.flush()

            entry = TournamentEntry(
                tournament_id=tournament.id,
                player_id=player.id,
                status=status,
            )
            db.add(entry)
            db.flush()

            for round_num, to_par, holes_played in rounds:
                db.add_all(make_round_scores(entry.id, round_num, to_par, holes_played))

        db.commit()
        print(
            f"Seeded '{tournament.name}' (id={tournament.id}) with {len(sample_field)} players!"
        )


if __name__ == "__main__":
    seed()
