from uuid import uuid4

from fastapi.testclient import TestClient

from main import limiter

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


def sample_holes() -> list[dict[str, int]]:
    return [{"hole_number": idx + 1, "par": par} for idx, par in enumerate(COURSE_PARS)]


def build_score_holes(to_par: int, count: int = 18) -> list[dict[str, int]]:
    offsets = [0] * count
    step = -1 if to_par < 0 else 1
    for i in range(abs(to_par)):
        offsets[i % count] += step
    return [
        {"hole_number": idx + 1, "strokes": COURSE_PARS[idx] + offsets[idx]}
        for idx in range(count)
    ]


def register_and_login(
    client: TestClient, label: str, password: str = "password123"
) -> tuple[str, dict[str, str]]:
    email = f"{label}-{uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201
    assert "password_hash" not in reg.json()

    login = client.post(
        "/auth/login",
        data={"username": email, "password": password},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    return email, {"Authorization": f"Bearer {token}"}


def create_tournament(client: TestClient, headers: dict[str, str]) -> int:
    res = client.post(
        "/tournaments",
        headers=headers,
        json={
            "name": "Pytest Open",
            "course_name": "Test Links",
            "start_date": "2026-08-01",
            "end_date": "2026-08-04",
            "total_rounds": 4,
            "holes": sample_holes(),
        },
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_health_db(client: TestClient) -> None:
    res = client.get("/health/db")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "connected"}


def test_auth_lifecycle_and_mass_assignment_block(client: TestClient) -> None:
    # Block sneaky role escalation via extra="forbid"
    sneaky = client.post(
        "/auth/register",
        json={
            "email": f"sneaky-{uuid4().hex[:8]}@example.com",
            "password": "password123",
            "role": "admin",
        },
    )
    assert sneaky.status_code == 422

    email, headers = register_and_login(client, "alice")

    # Duplicate email returns 409
    dup = client.post(
        "/auth/register",
        json={"email": email, "password": "password123"},
    )
    assert dup.status_code == 409

    # Wrong password returns 401
    bad_login = client.post(
        "/auth/login",
        data={"username": email, "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    # /users/me requires valid bearer token
    assert client.get("/users/me").status_code == 401
    assert (
        client.get(
            "/users/me", headers={"Authorization": "Bearer not-a-real-jwt"}
        ).status_code
        == 401
    )
    me = client.get("/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["role"] == "organizer"


def test_bola_ownership_and_completed_lock(client: TestClient) -> None:
    _, headers_a = register_and_login(client, "org-a")
    _, headers_b = register_and_login(client, "org-b")

    tournament_id = create_tournament(client, headers_a)
    player_res = client.post(
        "/players",
        headers=headers_a,
        json={"full_name": "Owner A Golfer", "country_code": "usa"},
    )
    assert player_res.status_code == 201
    player_id = player_res.json()["id"]
    assert player_res.json()["country_code"] == "USA"

    # Organizer B is blocked from modifying Organizer A's tournament
    assert (
        client.patch(
            f"/tournaments/{tournament_id}",
            headers=headers_b,
            json={"name": "Hijacked"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/tournaments/{tournament_id}/entries",
            headers=headers_b,
            json={"player_id": player_id},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/tournaments/{tournament_id}/scores",
            headers=headers_b,
            json={
                "player_id": player_id,
                "round_number": 1,
                "holes": [{"hole_number": 1, "strokes": 4}],
            },
        ).status_code
        == 403
    )

    # Organizer A enters player and locks tournament as completed
    assert (
        client.post(
            f"/tournaments/{tournament_id}/entries",
            headers=headers_a,
            json={"player_id": player_id},
        ).status_code
        == 201
    )
    assert (
        client.patch(
            f"/tournaments/{tournament_id}",
            headers=headers_a,
            json={"status": "completed"},
        ).status_code
        == 200
    )

    # Scores cannot be modified after completion
    locked = client.post(
        f"/tournaments/{tournament_id}/scores",
        headers=headers_a,
        json={
            "player_id": player_id,
            "round_number": 1,
            "holes": [{"hole_number": 1, "strokes": 4}],
        },
    )
    assert locked.status_code == 409


def test_validation_and_score_upsert(client: TestClient) -> None:
    _, headers = register_and_login(client, "upsert-org")

    # Invalid date order rejected with 422
    bad_dates = client.post(
        "/tournaments",
        headers=headers,
        json={
            "name": "Backwards Dates",
            "course_name": "Test Links",
            "start_date": "2026-08-10",
            "end_date": "2026-08-05",
            "total_rounds": 4,
            "holes": sample_holes(),
        },
    )
    assert bad_dates.status_code == 422

    tournament_id = create_tournament(client, headers)
    player_id = client.post(
        "/players",
        headers=headers,
        json={"full_name": "Upsert Golfer", "country_code": "irl"},
    ).json()["id"]
    client.post(
        f"/tournaments/{tournament_id}/entries",
        headers=headers,
        json={"player_id": player_id},
    )

    # Reject hole 19 and strokes 0
    assert (
        client.post(
            f"/tournaments/{tournament_id}/scores",
            headers=headers,
            json={
                "player_id": player_id,
                "round_number": 1,
                "holes": [{"hole_number": 19, "strokes": 4}],
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/tournaments/{tournament_id}/scores",
            headers=headers,
            json={
                "player_id": player_id,
                "round_number": 1,
                "holes": [{"hole_number": 1, "strokes": 0}],
            },
        ).status_code
        == 422
    )

    # Insert holes 1 (par 4 -> 3) and 2 (par 5 -> 4): total -2
    first = client.post(
        f"/tournaments/{tournament_id}/scores",
        headers=headers,
        json={
            "player_id": player_id,
            "round_number": 1,
            "holes": [
                {"hole_number": 1, "strokes": 3},
                {"hole_number": 2, "strokes": 4},
            ],
        },
    )
    assert first.status_code == 200
    board = client.get(f"/tournaments/{tournament_id}/leaderboard").json()
    assert board["leaderboard"][0]["display_to_par"] == "-2"

    # Upsert hole 1 to par (4): total becomes -1, thru remains 2
    second = client.post(
        f"/tournaments/{tournament_id}/scores",
        headers=headers,
        json={
            "player_id": player_id,
            "round_number": 1,
            "holes": [{"hole_number": 1, "strokes": 4}],
        },
    )
    assert second.status_code == 200
    board = client.get(f"/tournaments/{tournament_id}/leaderboard").json()
    assert board["leaderboard"][0]["display_to_par"] == "-1"
    assert board["leaderboard"][0]["thru"] == 2


def test_leaderboard_ties_thru_cut_wd_and_search(client: TestClient) -> None:
    _, headers = register_and_login(client, "board-org")
    tournament_id = create_tournament(client, headers)

    field = [
        ("Leader One", "USA", "active", -4, 18),
        ("Leader Two", "NIR", "active", -4, 15),
        ("Third Place", "ESP", "active", -2, 18),
        ("Missed Cut", "ENG", "cut", 3, 18),
        ("Withdrew Early", "USA", "withdrawn", -5, 9),
    ]
    for name, country, status, to_par, thru in field:
        pid = client.post(
            "/players",
            headers=headers,
            json={"full_name": name, "country_code": country},
        ).json()["id"]
        client.post(
            f"/tournaments/{tournament_id}/entries",
            headers=headers,
            json={"player_id": pid, "status": status},
        )
        client.post(
            f"/tournaments/{tournament_id}/scores",
            headers=headers,
            json={
                "player_id": pid,
                "round_number": 1,
                "holes": build_score_holes(to_par, thru),
            },
        )

    res = client.get(f"/tournaments/{tournament_id}/leaderboard")
    assert res.status_code == 200
    rows = res.json()["leaderboard"]

    assert [r["player"] for r in rows] == [
        "Leader One",
        "Leader Two",
        "Third Place",
        "Missed Cut",
        "Withdrew Early",
    ]
    assert [r["position"] for r in rows] == ["T1", "T1", "3", "CUT", "WD"]
    assert [r["display_thru"] for r in rows] == ["F", "15", "F", "F", "9"]
    assert [r["display_to_par"] for r in rows] == ["-4", "-4", "-2", "+3", "-5"]

    # Filtering by name must preserve the tie label T1
    filtered = client.get(
        f"/tournaments/{tournament_id}/leaderboard",
        params={"search": "Leader Two"},
    ).json()
    assert filtered["total_entries"] == 1
    assert filtered["leaderboard"][0]["position"] == "T1"


def test_cors_preflight(client: TestClient) -> None:
    allowed = client.options(
        "/tournaments",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"

    blocked = client.options(
        "/tournaments",
        headers={
            "Origin": "https://evil-site.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.status_code == 400
    assert "access-control-allow-origin" not in blocked.headers


def test_login_rate_limit(client: TestClient) -> None:
    limiter.enabled = True
    limiter.reset()
    try:
        for _ in range(10):
            res = client.post(
                "/auth/login",
                data={
                    "username": "nobody@example.com",
                    "password": "wrongpassword",
                },
            )
            assert res.status_code == 401

        throttled = client.post(
            "/auth/login",
            data={
                "username": "nobody@example.com",
                "password": "wrongpassword",
            },
        )
        assert throttled.status_code == 429
    finally:
        limiter.reset()
        limiter.enabled = False
