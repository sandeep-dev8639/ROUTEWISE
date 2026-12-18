"""Reusable route-comparison logic for ROUTEWISE."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import db


SUPPORTED_ORIGIN = "Demo Campus"
SUPPORTED_DESTINATION = "Central Station"
MESSAGE_ROLES = {"user", "assistant"}

PRIORITY_FIELDS = {
    "fastest": "duration_min",
    "cheapest": "cost",
    "fewest_transfers": "transfers",
}


def create_chat(db_path: str | Path = db.DB_PATH) -> str:
    """Create and return an anonymous chat ID."""
    db.initialize_database(db_path)
    chat_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    db.insert_chat(chat_id, created_at, db_path)
    return chat_id


def save_message(
    chat_id: str,
    role: str,
    content: str,
    db_path: str | Path = db.DB_PATH,
) -> int:
    """Validate and save one user or assistant message."""
    _validate_chat_id(chat_id)
    if not isinstance(role, str) or role not in MESSAGE_ROLES:
        raise ValueError("role must be 'user' or 'assistant'.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("content must be a non-empty string.")

    created_at = datetime.now(timezone.utc).isoformat()
    return db.insert_message(chat_id, role, content, created_at, db_path)


def submit_chat_message(
    chat_id: str,
    message: str,
    db_path: str | Path = db.DB_PATH,
    route_context: str | None = None,
) -> dict[str, object]:
    """Get an AI answer, then save the successful user/assistant exchange."""
    _validate_chat_id(chat_id)
    if not isinstance(message, str) or not message.strip():
        raise ValueError("message must be a non-empty string.")

    load_messages(chat_id, db_path)

    import ai

    if route_context and route_context.strip():
        answer, tool_result = ai.ask_routewise_with_details(
            message,
            db_path,
            route_context=route_context.strip(),
        )
    else:
        answer, tool_result = ai.ask_routewise_with_details(message, db_path)
    save_message(chat_id, "user", message, db_path)
    save_message(chat_id, "assistant", answer, db_path)

    return {
        "answer": answer,
        "tool_used": tool_result is not None,
        "routes": tool_result["routes"] if tool_result is not None else [],
        "tool_result": tool_result,
    }


def load_messages(
    chat_id: str,
    db_path: str | Path = db.DB_PATH,
) -> list[dict[str, str | int]]:
    """Return one chat's saved messages in chronological order."""
    _validate_chat_id(chat_id)
    return db.fetch_messages(chat_id, db_path)


def _validate_chat_id(chat_id: str) -> None:
    if not isinstance(chat_id, str):
        raise ValueError("chat_id must be a valid anonymous chat ID.")

    try:
        is_valid = UUID(chat_id).hex == chat_id
    except ValueError:
        is_valid = False

    if not is_valid:
        raise ValueError("chat_id must be a valid anonymous chat ID.")


def compare_routes(
    origin: str,
    destination: str,
    priority: str,
    db_path: str | Path = db.DB_PATH,
) -> dict[str, object]:
    """Rank the supported SQLite sample journey by the requested priority."""
    if not isinstance(priority, str) or priority not in PRIORITY_FIELDS:
        raise ValueError(
            "priority must be fastest, cheapest, or fewest_transfers."
        )

    if (
        not isinstance(origin, str)
        or not isinstance(destination, str)
        or origin.strip() != SUPPORTED_ORIGIN
        or destination.strip() != SUPPORTED_DESTINATION
    ):
        raise ValueError(
            "Only the sample journey from Demo Campus to Central Station is supported."
        )

    routes = db.fetch_routes(origin.strip(), destination.strip(), db_path)
    if not routes:
        raise ValueError("No sample routes were found for this journey.")

    metric = PRIORITY_FIELDS[priority]
    ranked_routes = sorted(
        routes,
        key=lambda route: (route[metric], route["route_id"]),
    )
    routes = [route.copy() for route in ranked_routes]
    recommended = routes[0]

    if priority == "fastest":
        reason = f"Shortest sample duration: {recommended['duration_min']} minutes."
    elif priority == "cheapest":
        reason = f"Lowest sample cost: {recommended['cost']:g}."
    else:
        reason = f"Fewest sample transfers: {recommended['transfers']}."

    return {
        "origin": origin.strip(),
        "destination": destination.strip(),
        "priority": priority,
        "recommended_route_id": recommended["route_id"],
        "recommendation_reason": reason,
        "routes": routes,
    }


TRAFFIC_LEVELS = {
    "Clear": {
        "multiplier": 1.00,
        "score": 95.0,
        "color": [22, 163, 74, 230],
        "hex": "#16a34a",
        "badge": ":green-badge[Clear traffic]",
    },
    "Light": {
        "multiplier": 1.12,
        "score": 78.0,
        "color": [37, 99, 235, 230],
        "hex": "#2563eb",
        "badge": ":blue-badge[Light traffic]",
    },
    "Moderate": {
        "multiplier": 1.32,
        "score": 52.0,
        "color": [217, 119, 6, 230],
        "hex": "#d97706",
        "badge": ":orange-badge[Moderate traffic]",
    },
    "Heavy": {
        "multiplier": 1.75,
        "score": 20.0,
        "color": [220, 38, 38, 230],
        "hex": "#dc2626",
        "badge": ":red-badge[Heavy traffic]",
    },
}


def _estimate_road_quality_and_safety(
    route: dict[str, object],
    traffic_level: str,
) -> tuple[float, float]:
    """Derive illustrative 1-10 road quality and safety scores from route metadata."""
    distance_km = max(0.5, float(route.get("distance_km", 1.0)))
    directions = route.get("directions") or []
    step_count = len(directions) if isinstance(directions, list) else 1

    highway_hits = 0
    if isinstance(directions, list):
        for step in directions:
            road_name = str(step.get("Road", "")).upper()
            if any(token in road_name for token in ("NH", "SH", "HIGHWAY", "EXPRESSWAY", "ORR", "RING")):
                highway_hits += 1

    highway_ratio = min(1.0, highway_hits / max(1, step_count))
    turns_per_10km = step_count / max(1.0, distance_km / 10.0)

    road_quality = 7.0 + (highway_ratio * 2.2) - min(1.2, turns_per_10km * 0.08)
    road_quality = round(max(5.5, min(9.6, road_quality)), 1)

    congestion_penalty = {
        "Clear": 0.0,
        "Light": 0.3,
        "Moderate": 0.9,
        "Heavy": 1.8,
    }.get(traffic_level, 0.5)

    safety = 8.4 + (highway_ratio * 0.8) - min(1.4, turns_per_10km * 0.09) - congestion_penalty
    safety = round(max(5.0, min(9.6, safety)), 1)
    return road_quality, safety


def analyze_traffic_routes(
    routes: list[dict[str, object]],
    *,
    heavy_route_one: bool = True,
) -> dict[str, object]:
    """Rank up to 4 shortest routes and switch away from Route 1 if traffic is heavy."""
    if not routes:
        raise ValueError("At least one route is required for traffic analysis.")

    sorted_candidates = sorted(
        routes,
        key=lambda item: (
            float(item.get("distance_km", 0.0)),
            float(item.get("duration_seconds", 0.0)),
        ),
    )[:4]

    traffic_pattern = (
        ("Heavy", "Light", "Clear", "Moderate")
        if heavy_route_one
        else ("Light", "Clear", "Moderate", "Light")
    )

    analyzed_routes: list[dict[str, object]] = []
    for index, raw_route in enumerate(sorted_candidates):
        route_number = index + 1
        traffic_level = traffic_pattern[index % len(traffic_pattern)]
        traffic_meta = TRAFFIC_LEVELS[traffic_level]
        base_duration = max(60.0, float(raw_route.get("duration_seconds", 60.0)))
        adjusted_duration = round(base_duration * float(traffic_meta["multiplier"]))
        road_quality, safety = _estimate_road_quality_and_safety(raw_route, traffic_level)

        route_copy = dict(raw_route)
        route_copy["route_number"] = route_number
        route_copy["route_label"] = f"Route {route_number}"
        route_copy["base_duration_seconds"] = base_duration
        route_copy["traffic_level"] = traffic_level
        route_copy["traffic_duration_seconds"] = float(adjusted_duration)
        route_copy["traffic_color"] = traffic_meta["color"]
        route_copy["traffic_hex"] = traffic_meta["hex"]
        route_copy["traffic_badge"] = traffic_meta["badge"]
        route_copy["road_quality_score"] = road_quality
        route_copy["safety_score"] = safety
        analyzed_routes.append(route_copy)

    non_heavy = [r for r in analyzed_routes if r["traffic_level"] != "Heavy"]
    if non_heavy:
        recommended = min(
            non_heavy,
            key=lambda r: (
                float(r["traffic_duration_seconds"]),
                float(r["distance_km"]),
                int(r["route_number"]),
            ),
        )
    else:
        recommended = analyzed_routes[0]

    switched = (
        analyzed_routes[0]["traffic_level"] == "Heavy"
        and recommended["route_number"] != 1
    )
    if switched:
        switch_reason = (
            f"Route 1 has Heavy traffic (simulated delay), so ROUTEWISE automatically "
            f"recommends Route {recommended['route_number']} ({recommended['traffic_level']} traffic) "
            f"as the best alternative route."
        )
    else:
        switch_reason = (
            f"Route {recommended['route_number']} has {recommended['traffic_level']} traffic "
            f"and offers the best overall travel time."
        )

    return {
        "routes": analyzed_routes,
        "recommended_route": recommended,
        "switched_from_route_one": switched,
        "switch_reason": switch_reason,
    }


def recommend_smart_route(analyzed_routes: list[dict[str, object]]) -> dict[str, object]:
    """Score multiple routes across distance, travel time, traffic, road quality, and safety."""
    if not analyzed_routes:
        raise ValueError("At least one analyzed route is required for AI smart recommendation.")

    min_distance = min(float(r["distance_km"]) for r in analyzed_routes)
    min_time = min(float(r["traffic_duration_seconds"]) for r in analyzed_routes)

    scored_routes: list[dict[str, object]] = []
    for route in analyzed_routes:
        distance_km = max(0.1, float(route["distance_km"]))
        travel_sec = max(60.0, float(route["traffic_duration_seconds"]))
        traffic_level = str(route.get("traffic_level", "Light"))
        road_quality = float(route.get("road_quality_score", 7.5))
        safety = float(route.get("safety_score", 7.5))

        distance_score = min(100.0, (min_distance / distance_km) * 100.0)
        time_score = min(100.0, (min_time / travel_sec) * 100.0)
        traffic_score = float(TRAFFIC_LEVELS.get(traffic_level, TRAFFIC_LEVELS["Light"])["score"])
        quality_score = min(100.0, road_quality * 10.0)
        safety_score = min(100.0, safety * 10.0)

        smart_score = round(
            0.20 * distance_score
            + 0.25 * time_score
            + 0.25 * traffic_score
            + 0.15 * quality_score
            + 0.15 * safety_score,
            1,
        )

        scored_entry = dict(route)
        scored_entry["smart_score"] = smart_score
        scored_entry["factor_scores"] = {
            "distance": round(distance_score, 1),
            "travel_time": round(time_score, 1),
            "traffic": round(traffic_score, 1),
            "road_quality": round(quality_score, 1),
            "safety": round(safety_score, 1),
        }
        scored_routes.append(scored_entry)

    ranked_routes = sorted(
        scored_routes,
        key=lambda r: (-float(r["smart_score"]), int(r.get("route_number", 99))),
    )
    winner = ranked_routes[0]

    summary_reason = (
        f"{winner['route_label']} scored highest ({winner['smart_score']}/100) across "
        f"Distance ({winner['distance_km']:.2f} km), Travel time, Traffic ({winner['traffic_level']}), "
        f"Road quality ({winner['road_quality_score']}/10), and Safety ({winner['safety_score']}/10)."
    )

    return {
        "recommended_route": winner,
        "ranked_routes": ranked_routes,
        "summary_reason": summary_reason,
    }


WEATHER_RISK_PENALTIES = {
    "Clear": 0.0,
    "Rain": 14.0,
    "Fog / Low Visibility": 22.0,
}

TIME_RISK_PENALTIES = {
    "Daytime": 0.0,
    "Evening Peak": 10.0,
    "Late Night": 16.0,
}


def predict_route_accident_risk(
    analyzed_routes: list[dict[str, object]],
    *,
    weather: str = "Clear",
    time_of_day: str = "Daytime",
) -> dict[str, object]:
    """Estimate illustrative accident risk per route and suggest a safer alternative."""
    if not analyzed_routes:
        raise ValueError("At least one analyzed route is required for accident risk prediction.")
    if weather not in WEATHER_RISK_PENALTIES:
        raise ValueError("weather must be Clear, Rain, or Fog / Low Visibility.")
    if time_of_day not in TIME_RISK_PENALTIES:
        raise ValueError("time_of_day must be Daytime, Evening Peak, or Late Night.")

    weather_penalty = WEATHER_RISK_PENALTIES[weather]
    time_penalty = TIME_RISK_PENALTIES[time_of_day]

    traffic_risk_map = {
        "Clear": 12.0,
        "Light": 20.0,
        "Moderate": 36.0,
        "Heavy": 52.0,
    }

    evaluated: list[dict[str, object]] = []
    for route in analyzed_routes:
        distance_km = max(0.5, float(route.get("distance_km", 1.0)))
        directions = route.get("directions") or []
        step_count = len(directions) if isinstance(directions, list) else 1
        turns_per_10km = step_count / max(1.0, distance_km / 10.0)

        traffic_level = str(route.get("traffic_level", "Light"))
        road_quality = float(route.get("road_quality_score", 7.5))
        safety_score = float(route.get("safety_score", 7.5))

        base_traffic_risk = traffic_risk_map.get(traffic_level, 24.0)
        junction_risk = min(20.0, turns_per_10km * 1.6)
        quality_gap_risk = max(0.0, (10.0 - road_quality) * 2.5)
        safety_gap_risk = max(0.0, (10.0 - safety_score) * 2.0)

        raw_risk = (
            base_traffic_risk
            + junction_risk
            + quality_gap_risk
            + safety_gap_risk
            + weather_penalty
            + time_penalty
        ) / 1.45
        risk_percent = round(max(8.0, min(95.0, raw_risk)), 1)

        if risk_percent >= 60.0:
            risk_level = "High"
            risk_badge = ":red-badge[High risk]"
            risk_color = [220, 38, 38, 230]
        elif risk_percent >= 35.0:
            risk_level = "Moderate"
            risk_badge = ":orange-badge[Moderate risk]"
            risk_color = [217, 119, 6, 230]
        else:
            risk_level = "Low"
            risk_badge = ":green-badge[Low risk]"
            risk_color = [22, 163, 74, 230]

        factors: list[str] = []
        if traffic_level in ("Heavy", "Moderate"):
            factors.append(f"{traffic_level} congestion")
        if turns_per_10km >= 3.0:
            factors.append("High turn/junction density")
        if road_quality < 7.5:
            factors.append("Lower road quality")
        if weather != "Clear":
            factors.append(weather)
        if time_of_day != "Daytime":
            factors.append(time_of_day)
        if not factors:
            factors.append("Steady road flow and good visibility")

        entry = dict(route)
        entry["accident_risk_percent"] = risk_percent
        entry["risk_level"] = risk_level
        entry["risk_badge"] = risk_badge
        entry["risk_color"] = risk_color
        entry["risk_factors"] = factors
        evaluated.append(entry)

    safest_route = min(
        evaluated,
        key=lambda r: (
            float(r["accident_risk_percent"]),
            float(r["traffic_duration_seconds"]),
            int(r.get("route_number", 99)),
        ),
    )

    primary_route = evaluated[0]
    suggest_alternative = (
        safest_route["route_number"] != primary_route["route_number"]
        and float(primary_route["accident_risk_percent"]) > float(safest_route["accident_risk_percent"])
    )
    if suggest_alternative:
        suggestion_reason = (
            f"{primary_route['route_label']} has {primary_route['risk_level']} predicted accident risk "
            f"({primary_route['accident_risk_percent']}%). Suggested safer alternative: "
            f"{safest_route['route_label']} ({safest_route['risk_level']} risk at "
            f"{safest_route['accident_risk_percent']}%)."
        )
    else:
        suggestion_reason = (
            f"{safest_route['route_label']} has the lowest predicted accident risk "
            f"({safest_route['accident_risk_percent']}%, {safest_route['risk_level']} risk)."
        )

    return {
        "routes": evaluated,
        "recommended_safe_route": safest_route,
        "suggest_alternative": suggest_alternative,
        "suggestion_reason": suggestion_reason,
        "weather": weather,
        "time_of_day": time_of_day,
    }
