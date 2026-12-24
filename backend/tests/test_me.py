"""GET /me: the signed-in guard's name and open shift. Refusals are in test_gates.py."""

from tests.helpers import World


def test_without_a_shift(world: World) -> None:
    response = world.get("/me", world.sign_in()["access_token"])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"name": "Test Guard", "shift": None}


def test_with_an_open_shift_until_it_ends(world: World) -> None:
    token = world.sign_in()["access_token"]
    started = world.post("/shifts/start", {"gate_id": str(world.gate_id)}, token).json()
    assert world.get("/me", token).json() == {
        "name": "Test Guard",
        "shift": {
            "id": started["id"],
            "gate_id": str(world.gate_id),
            "gate_name": "Main gate",
            "started_at": started["started_at"],
        },
    }
    world.post("/shifts/end", token=token)
    assert world.get("/me", token).json()["shift"] is None


def test_shift_survives_its_gate_being_disabled(world: World) -> None:
    token = world.sign_in()["access_token"]
    world.post("/shifts/start", {"gate_id": str(world.gate_id)}, token)
    world.as_owner("UPDATE gates SET status = 'inactive' WHERE id = :g", g=world.gate_id)
    assert world.get("/me", token).json()["shift"]["gate_name"] == "Main gate"


def test_another_guards_shift_is_not_shown(world: World) -> None:
    other = world.sign_in(world.add_guard())["access_token"]
    world.post("/shifts/start", {"gate_id": str(world.gate_id)}, other)
    assert world.get("/me", world.sign_in()["access_token"]).json()["shift"] is None
