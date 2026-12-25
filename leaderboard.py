from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from models import Tournament


class LeaderboardRow(BaseModel):
    position: str
    rank: int | None
    player_id: int
    player: str
    country_code: str | None
    status: str
    to_par: int | None
    display_to_par: str
    total_strokes: int | None
    current_round: int | None
    thru: int
    display_thru: str
    holes_played: int


class LeaderboardResponse(BaseModel):
    tournament_id: int
    tournament_name: str
    course_name: str
    status: str
    round_filter: int | None
    limit: int
    offset: int
    total_entries: int
    leaderboard: list[LeaderboardRow]


def format_position(
    status: str, holes_played: int, rank: int | None, tie_count: int
) -> str:
    if status == "cut":
        return "CUT"
    if status == "withdrawn":
        return "WD"
    if holes_played == 0 or rank is None:
        return "-"
    return f"T{rank}" if tie_count > 1 else str(rank)


def format_to_par(to_par: int | None, holes_played: int) -> str:
    if holes_played == 0 or to_par is None:
        return "-"
    if to_par == 0:
        return "E"
    return f"+{to_par}" if to_par > 0 else str(to_par)


def format_thru(thru: int, holes_played: int) -> str:
    if holes_played == 0 or thru == 0:
        return "-"
    return "F" if thru == 18 else str(thru)


def get_tournament_leaderboard(
    db: Session,
    tournament: Tournament,
    *,
    round_number: int | None = None,
    status_filter: Literal["active", "cut", "withdrawn"] | None = None,
    search: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> LeaderboardResponse:
    params: dict[str, object] = {
        "tournament_id": tournament.id,
        "limit": limit,
        "offset": offset,
    }

    # Append static SQL clauses only when a filter is provided (100% parameterized)
    round_clause = ""
    if round_number is not None:
        round_clause = "AND hs.round_number = :round_number"
        params["round_number"] = round_number

    outer_clauses: list[str] = []
    if status_filter is not None:
        outer_clauses.append("AND status = :status_filter")
        params["status_filter"] = status_filter
    if search is not None:
        outer_clauses.append("AND full_name ILIKE :search")
        params["search"] = f"%{search}%"
    outer_where = " ".join(outer_clauses)

    cte_sql = f"""
        WITH filtered_scores AS (
            SELECT
                hs.entry_id,
                hs.round_number,
                hs.hole_number,
                hs.strokes,
                (hs.strokes - ch.par) AS hole_to_par
            FROM hole_scores hs
            JOIN tournament_entries te ON te.id = hs.entry_id
            JOIN course_holes ch
              ON ch.tournament_id = te.tournament_id
             AND ch.hole_number = hs.hole_number
            WHERE te.tournament_id = :tournament_id
            {round_clause}
        ),
        latest_round AS (
            SELECT entry_id, MAX(round_number) AS current_round
            FROM filtered_scores
            GROUP BY entry_id
        ),
        aggregated AS (
            SELECT
                te.id AS entry_id,
                p.id AS player_id,
                p.full_name,
                p.country_code,
                te.status,
                COUNT(fs.hole_number) AS holes_played,
                lr.current_round,
                COUNT(fs.hole_number) FILTER (
                    WHERE fs.round_number = lr.current_round
                ) AS thru,
                SUM(fs.strokes) AS total_strokes,
                SUM(fs.hole_to_par) AS to_par
            FROM tournament_entries te
            JOIN players p ON p.id = te.player_id
            LEFT JOIN filtered_scores fs ON fs.entry_id = te.id
            LEFT JOIN latest_round lr ON lr.entry_id = te.id
            WHERE te.tournament_id = :tournament_id
            GROUP BY te.id, p.id, p.full_name, p.country_code, te.status, lr.current_round
        ),
        ranked AS (
            SELECT
                *,
                CASE
                    WHEN status = 'active' AND holes_played > 0 THEN 0
                    WHEN status = 'active' AND holes_played = 0 THEN 1
                    WHEN status = 'cut' THEN 2
                    ELSE 3
                END AS sort_group,
                CASE
                    WHEN status = 'active' AND holes_played > 0 THEN
                        RANK() OVER (
                            PARTITION BY (status = 'active' AND holes_played > 0)
                            ORDER BY to_par ASC
                        )
                END AS rank
            FROM aggregated
        ),
        with_ties AS (
            SELECT
                *,
                CASE
                    WHEN rank IS NOT NULL THEN COUNT(*) OVER (PARTITION BY rank)
                    ELSE 0
                END AS tie_count
            FROM ranked
        )
    """

    count_query = text(
        f"{cte_sql} SELECT COUNT(*) FROM with_ties WHERE 1=1 {outer_where}"
    )
    total_entries = int(db.execute(count_query, params).scalar_one())

    rows_query = text(
        f"""
        {cte_sql}
        SELECT *
        FROM with_ties
        WHERE 1=1 {outer_where}
        ORDER BY sort_group ASC, to_par ASC NULLS LAST, thru DESC, full_name ASC
        LIMIT :limit OFFSET :offset
        """
    )
    rows = db.execute(rows_query, params).mappings().all()

    leaderboard = [
        LeaderboardRow(
            position=format_position(
                row["status"], row["holes_played"], row["rank"], row["tie_count"]
            ),
            rank=row["rank"],
            player_id=row["player_id"],
            player=row["full_name"],
            country_code=row["country_code"],
            status=row["status"],
            to_par=row["to_par"],
            display_to_par=format_to_par(row["to_par"], row["holes_played"]),
            total_strokes=row["total_strokes"],
            current_round=row["current_round"],
            thru=row["thru"],
            display_thru=format_thru(row["thru"], row["holes_played"]),
            holes_played=row["holes_played"],
        )
        for row in rows
    ]

    return LeaderboardResponse(
        tournament_id=tournament.id,
        tournament_name=tournament.name,
        course_name=tournament.course_name,
        status=tournament.status,
        round_filter=round_number,
        limit=limit,
        offset=offset,
        total_entries=total_entries,
        leaderboard=leaderboard,
    )
