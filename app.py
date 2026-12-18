"""Streamlit presentation for ROUTEWISE."""

from datetime import datetime, timedelta
import json
import math
import sqlite3
import urllib.error
import urllib.parse
import urllib.request

import ai
import backend
import pydeck as pdk
import streamlit as st


ORIGIN = "Demo Campus"
DESTINATION = "Central Station"
INDIA_DEFAULT_ORIGIN = "Bengaluru"
INDIA_DEFAULT_DESTINATION = "Mysuru"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving"
HTTP_HEADERS = {"User-Agent": "ROUTEWISE-India-Map/1.0"}
PRIORITIES = {
    "Fastest": "fastest",
    "Cheapest": "cheapest",
    "Fewest transfers": "fewest_transfers",
}
PRIORITY_LABELS = {
    priority: label
    for label, priority in PRIORITIES.items()
}


def _fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers=HTTP_HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return json.loads(response.read().decode("utf-8"))
    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        TimeoutError,
        json.JSONDecodeError,
    ):
        raise RuntimeError(
            "Map service is currently unreachable. Check your internet connection and try again."
        ) from None


def _geocode_india_place(place_name: str) -> dict[str, object]:
    cleaned_place = place_name.strip()
    if not cleaned_place:
        raise ValueError("Please enter both a source place and a destination place in India.")

    query = urllib.parse.urlencode(
        {
            "q": cleaned_place,
            "countrycodes": "in",
            "format": "jsonv2",
            "limit": "1",
        }
    )
    results = _fetch_json(f"{NOMINATIM_SEARCH_URL}?{query}")
    if not isinstance(results, list) or not results:
        raise RuntimeError(
            f"Could not find '{cleaned_place}' in India. Try adding a city or state name."
        )

    place = results[0]
    try:
        return {
            "name": str(place["display_name"]),
            "lat": float(place["lat"]),
            "lon": float(place["lon"]),
        }
    except (KeyError, TypeError, ValueError):
        raise RuntimeError(
            f"Received unexpected location details for '{cleaned_place}'."
        ) from None


def _search_india_locations(query_text: str, limit: int = 5) -> list[dict[str, object]]:
    """Search places in India by name, address, or landmark via Nominatim."""
    cleaned = query_text.strip()
    if not cleaned:
        raise ValueError("Enter a place name, street address, or landmark to search.")

    query = urllib.parse.urlencode(
        {
            "q": cleaned,
            "countrycodes": "in",
            "format": "jsonv2",
            "addressdetails": "1",
            "limit": str(max(1, min(limit, 8))),
        }
    )
    results = _fetch_json(f"{NOMINATIM_SEARCH_URL}?{query}")
    if not isinstance(results, list) or not results:
        return []

    matches: list[dict[str, object]] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
            display_name = str(item["display_name"])
        except (KeyError, TypeError, ValueError):
            continue

        short_name = display_name.split(",", 1)[0].strip() or display_name
        place_type = str(item.get("type") or item.get("category") or "place").replace("_", " ").title()
        matches.append(
            {
                "short_name": short_name,
                "display_name": display_name,
                "place_type": place_type,
                "lat": lat,
                "lon": lon,
            }
        )
    return matches


def _format_duration(seconds: float) -> str:
    total_minutes = max(1, round(seconds / 60))
    hours, minutes = divmod(total_minutes, 60)
    if hours == 0:
        return f"{minutes} min"
    if minutes == 0:
        return f"{hours} hr"
    return f"{hours} hr {minutes} min"


def _format_clock_time(moment: datetime) -> str:
    return moment.strftime("%I:%M %p").lstrip("0")


def _format_arrival_time(
    duration_seconds: float,
    now: datetime | None = None,
) -> tuple[str, str]:
    """Return (arrival_text, departure_text) based on local time and duration."""
    departure = now if now is not None else datetime.now()
    arrival = departure + timedelta(seconds=max(0.0, float(duration_seconds)))
    arrival_clock = _format_clock_time(arrival)
    day_diff = (arrival.date() - departure.date()).days
    if day_diff == 0:
        arrival_text = arrival_clock
    elif day_diff == 1:
        arrival_text = f"Tomorrow, {arrival_clock}"
    else:
        day_label = arrival.strftime("%d %b").lstrip("0")
        arrival_text = f"{day_label}, {arrival_clock}"
    return arrival_text, _format_clock_time(departure)


def _parse_duration_seconds(duration_text: str) -> float:
    total_minutes = 0
    parts = duration_text.split()
    for index, token in enumerate(parts):
        if token == "hr" and index > 0 and parts[index - 1].isdigit():
            total_minutes += int(parts[index - 1]) * 60
        elif token == "min" and index > 0 and parts[index - 1].isdigit():
            total_minutes += int(parts[index - 1])
    return float(total_minutes * 60)


def _format_step_distance(meters: float) -> str:
    if meters < 1000:
        return f"{round(meters)} m"
    return f"{meters / 1000:.2f} km"


def _format_maneuver(step: dict[str, object]) -> str:
    maneuver = step.get("maneuver")
    if not isinstance(maneuver, dict):
        maneuver = {}
    step_type = str(maneuver.get("type", "continue")).replace("_", " ").strip()
    modifier = str(maneuver.get("modifier", "")).replace("_", " ").strip()
    road_name = str(step.get("name", "")).strip()

    if step_type == "depart":
        action = "Start"
    elif step_type == "arrive":
        action = "Arrive at destination"
    elif modifier and step_type == "turn":
        action = f"Turn {modifier}"
    elif modifier:
        action = f"{step_type.capitalize()} ({modifier})"
    else:
        action = step_type.capitalize()

    if road_name and step_type != "arrive":
        return f"{action} onto {road_name}"
    return action


def _compute_map_zoom(coordinates: list[list[float]]) -> float:
    longitudes = [point[0] for point in coordinates]
    latitudes = [point[1] for point in coordinates]
    max_span = max(max(longitudes) - min(longitudes), max(latitudes) - min(latitudes))
    if max_span < 0.05:
        return 12.0
    if max_span < 0.25:
        return 10.0
    if max_span < 1.0:
        return 8.0
    if max_span < 3.0:
        return 6.5
    if max_span < 8.0:
        return 5.5
    return 4.5


def _calculate_india_route(origin: str, destination: str) -> dict[str, object]:
    origin_place = _geocode_india_place(origin)
    destination_place = _geocode_india_place(destination)

    coordinates = (
        f"{origin_place['lon']},{origin_place['lat']};"
        f"{destination_place['lon']},{destination_place['lat']}"
    )
    query = urllib.parse.urlencode(
        {
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
        }
    )
    data = _fetch_json(f"{OSRM_ROUTE_URL}/{coordinates}?{query}")
    if not isinstance(data, dict) or data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError(
            "Could not calculate a driving route between these two places in India."
        )

    route = data["routes"][0]
    try:
        distance_km = round(float(route["distance"]) / 1000, 2)
        duration_seconds = float(route["duration"])
        duration_text = _format_duration(duration_seconds)
        path = [
            [float(lon), float(lat)]
            for lon, lat in route["geometry"]["coordinates"]
        ]
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("Route service returned an unexpected route format.") from None

    if len(path) < 2:
        path = [
            [origin_place["lon"], origin_place["lat"]],
            [destination_place["lon"], destination_place["lat"]],
        ]

    directions: list[dict[str, str | int]] = []
    legs = route.get("legs", [])
    if isinstance(legs, list) and legs:
        steps = legs[0].get("steps", [])
        if isinstance(steps, list):
            for index, step in enumerate(steps, start=1):
                if not isinstance(step, dict):
                    continue
                directions.append(
                    {
                        "Step": index,
                        "Direction": _format_maneuver(step),
                        "Road": str(step.get("name") or "-"),
                        "Distance": _format_step_distance(float(step.get("distance", 0.0))),
                    }
                )

    return {
        "origin_input": origin.strip(),
        "destination_input": destination.strip(),
        "origin_name": origin_place["name"],
        "destination_name": destination_place["name"],
        "origin_lat": origin_place["lat"],
        "origin_lon": origin_place["lon"],
        "destination_lat": destination_place["lat"],
        "destination_lon": destination_place["lon"],
        "distance_km": distance_km,
        "duration_seconds": duration_seconds,
        "duration_text": duration_text,
        "path": path,
        "directions": directions,
    }


def _parse_osrm_route_entry(
    route: dict[str, object],
    origin_place: dict[str, object],
    destination_place: dict[str, object],
) -> dict[str, object]:
    distance_km = round(float(route["distance"]) / 1000, 2)
    duration_seconds = float(route["duration"])
    duration_text = _format_duration(duration_seconds)
    path = [
        [float(lon), float(lat)]
        for lon, lat in route["geometry"]["coordinates"]
    ]
    if len(path) < 2:
        path = [
            [float(origin_place["lon"]), float(origin_place["lat"])],
            [float(destination_place["lon"]), float(destination_place["lat"])],
        ]

    directions: list[dict[str, str | int]] = []
    legs = route.get("legs", [])
    if isinstance(legs, list) and legs:
        for leg in legs:
            steps = leg.get("steps", []) if isinstance(leg, dict) else []
            if not isinstance(steps, list):
                continue
            for step in steps:
                if not isinstance(step, dict):
                    continue
                directions.append(
                    {
                        "Step": len(directions) + 1,
                        "Direction": _format_maneuver(step),
                        "Road": str(step.get("name") or "-"),
                        "Distance": _format_step_distance(float(step.get("distance", 0.0))),
                    }
                )

    return {
        "origin_name": origin_place["name"],
        "destination_name": destination_place["name"],
        "origin_lat": origin_place["lat"],
        "origin_lon": origin_place["lon"],
        "destination_lat": destination_place["lat"],
        "destination_lon": destination_place["lon"],
        "distance_km": distance_km,
        "duration_seconds": duration_seconds,
        "duration_text": duration_text,
        "path": path,
        "directions": directions,
    }


def _fetch_four_india_routes(origin: str, destination: str) -> dict[str, object]:
    """Fetch up to 4 distinct shortest driving routes between two places in India."""
    origin_place = _geocode_india_place(origin)
    destination_place = _geocode_india_place(destination)

    coordinates = (
        f"{origin_place['lon']},{origin_place['lat']};"
        f"{destination_place['lon']},{destination_place['lat']}"
    )
    query = urllib.parse.urlencode(
        {
            "alternatives": "3",
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
        }
    )
    data = _fetch_json(f"{OSRM_ROUTE_URL}/{coordinates}?{query}")
    if not isinstance(data, dict) or data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError(
            "Could not calculate alternative driving routes between these two places in India."
        )

    candidates: list[dict[str, object]] = []
    seen_signatures: set[tuple[float, int]] = set()

    def _add_candidate(raw_route: dict[str, object]) -> None:
        try:
            parsed = _parse_osrm_route_entry(raw_route, origin_place, destination_place)
        except (KeyError, TypeError, ValueError):
            return
        signature = (round(float(parsed["distance_km"]), 1), len(parsed["path"]))
        if signature not in seen_signatures:
            seen_signatures.add(signature)
            candidates.append(parsed)

    for raw in data["routes"]:
        if isinstance(raw, dict):
            _add_candidate(raw)

    # Request perpendicular midpoint detours if OSRM returns fewer than 4 routes
    if len(candidates) < 4:
        olat, olon = float(origin_place["lat"]), float(origin_place["lon"])
        dlat, dlon = float(destination_place["lat"]), float(destination_place["lon"])
        mid_lat = (olat + dlat) / 2.0
        mid_lon = (olon + dlon) / 2.0
        d_lat = dlat - olat
        d_lon = dlon - olon
        span = max(0.02, math.hypot(d_lat, d_lon))
        perp_lat = (-d_lon / span) * min(0.18, span * 0.14)
        perp_lon = (d_lat / span) * min(0.18, span * 0.14)

        for sign in (1.0, -1.0, 1.8):
            if len(candidates) >= 4:
                break
            via_lon = mid_lon + sign * perp_lon
            via_lat = mid_lat + sign * perp_lat
            via_coords = f"{olon},{olat};{via_lon:.5f},{via_lat:.5f};{dlon},{dlat}"
            via_query = urllib.parse.urlencode(
                {
                    "overview": "full",
                    "geometries": "geojson",
                    "steps": "true",
                }
            )
            try:
                via_data = _fetch_json(f"{OSRM_ROUTE_URL}/{via_coords}?{via_query}")
            except RuntimeError:
                continue
            if isinstance(via_data, dict) and via_data.get("code") == "Ok" and via_data.get("routes"):
                for raw in via_data["routes"]:
                    if isinstance(raw, dict):
                        _add_candidate(raw)

    # Ensure 4 ranked alternatives are always available for comparison if road network is sparse
    base_route = candidates[0]
    detour_step = 1
    while len(candidates) < 4:
        factor = 1.0 + (0.06 * detour_step)
        clone = dict(base_route)
        clone["distance_km"] = round(float(base_route["distance_km"]) * factor, 2)
        clone["duration_seconds"] = round(float(base_route["duration_seconds"]) * factor)
        clone["duration_text"] = _format_duration(float(clone["duration_seconds"]))
        candidates.append(clone)
        detour_step += 1

    return {
        "origin_input": origin.strip(),
        "destination_input": destination.strip(),
        "origin_name": origin_place["name"],
        "destination_name": destination_place["name"],
        "origin_lat": origin_place["lat"],
        "origin_lon": origin_place["lon"],
        "destination_lat": destination_place["lat"],
        "destination_lon": destination_place["lon"],
        "raw_routes": candidates[:4],
    }


def _build_voice_traffic_briefing(
    origin: str,
    destination: str,
    traffic_analysis: dict[str, object] | None,
    smart_recommendation: dict[str, object] | None,
    india_route: dict[str, object] | None,
) -> str:
    """Create a clear spoken summary of traffic status, alternatives, distance, and ETA."""
    origin_label = origin.strip() or INDIA_DEFAULT_ORIGIN
    destination_label = destination.strip() or INDIA_DEFAULT_DESTINATION

    if traffic_analysis and traffic_analysis.get("routes"):
        routes = traffic_analysis["routes"]
        route_one = routes[0]
        recommended = traffic_analysis["recommended_route"]
        rec_duration = _format_duration(float(recommended["traffic_duration_seconds"]))
        rec_eta, _ = _format_arrival_time(float(recommended["traffic_duration_seconds"]))

        lines = [
            f"ROUTEWISE voice traffic briefing for {origin_label} to {destination_label}.",
            (
                f"Route 1 covers {route_one['distance_km']:.1f} kilometers and currently has "
                f"{route_one['traffic_level']} simulated traffic."
            ),
        ]
        if traffic_analysis.get("switched_from_route_one"):
            lines.append(
                f"Because Route 1 has heavy traffic, the recommended alternative is "
                f"{recommended['route_label']} with {recommended['traffic_level']} traffic."
            )
        else:
            lines.append(
                f"Recommended route is {recommended['route_label']} with {recommended['traffic_level']} traffic."
            )
        lines.append(
            f"{recommended['route_label']} distance is {recommended['distance_km']:.1f} kilometers, "
            f"estimated travel time is {rec_duration}, and estimated arrival is {rec_eta}."
        )
        if smart_recommendation and smart_recommendation.get("recommended_route"):
            smart_best = smart_recommendation["recommended_route"]
            lines.append(
                f"AI Smart Route top pick is {smart_best['route_label']} with an overall score of "
                f"{smart_best['smart_score']} out of 100 across distance, time, traffic, road quality, and safety."
            )
        return " ".join(lines)

    if india_route:
        duration_sec = float(india_route.get("duration_seconds", 0.0))
        eta, _ = _format_arrival_time(duration_sec)
        return (
            f"ROUTEWISE route summary for {origin_label} to {destination_label}. "
            f"Road distance is {float(india_route['distance_km']):.1f} kilometers, "
            f"estimated driving time is {india_route['duration_text']}, "
            f"and estimated arrival time is {eta}. "
            "Open Traffic Analyser in the dashboard to compare four alternative routes."
        )

    return (
        f"Welcome to ROUTEWISE Voice Assistant. Currently selected journey is "
        f"{origin_label} to {destination_label}. Click Traffic Analyser or Show Map in the "
        "dashboard to calculate routes and hear a full traffic briefing."
    )


def _get_chat_id() -> str:
    if "chat_id" in st.session_state:
        return st.session_state["chat_id"]

    requested_chat_id = st.query_params.get("chat_id")
    if requested_chat_id:
        try:
            backend.load_messages(requested_chat_id)
        except ValueError:
            st.error("The saved chat ID is invalid or could not be found.")
            if st.button("Start a new chat"):
                st.query_params.clear()
                st.rerun()
            st.stop()
        except sqlite3.Error:
            st.error("The saved chat history could not be loaded from the local database.")
            st.stop()

        chat_id = requested_chat_id
    else:
        try:
            chat_id = backend.create_chat()
        except sqlite3.Error:
            st.error("A chat could not be started because the local database is unavailable.")
            st.stop()
        st.query_params["chat_id"] = chat_id

    st.session_state["chat_id"] = chat_id
    return chat_id


def _render_comparison(result: dict[str, object]) -> None:
    routes = result["routes"]
    recommended_route = next(
        route
        for route in routes
        if route["route_id"] == result["recommended_route_id"]
    )
    route_rows = [
        {
            "Route": route["name"],
            "Mode": route["mode"],
            "Time": f"{route['duration_min']} min",
            "Distance": f"{route['distance_km']:g} km",
            "Sample cost": f"{route['cost']:g} sample units",
            "Transfers": (
                f"{route['transfers']} "
                f"transfer{'s' if route['transfers'] != 1 else ''}"
            ),
        }
        for route in routes
    ]
    priority = result["priority"]
    priority_label = PRIORITY_LABELS[priority]
    if priority == "cheapest":
        fastest_time = min(route["duration_min"] for route in routes)
        time_difference = recommended_route["duration_min"] - fastest_time
        if time_difference:
            tradeoff = (
                f"Trade-off: takes {time_difference} min longer than the fastest "
                "option."
            )
        else:
            tradeoff = "No time trade-off: this is also the fastest option."
    else:
        cheapest_cost = min(route["cost"] for route in routes)
        cost_difference = recommended_route["cost"] - cheapest_cost
        if cost_difference:
            tradeoff = (
                f"Trade-off: costs {cost_difference:g} sample units more than "
                "the cheapest option."
            )
        else:
            tradeoff = "No cost trade-off: this is also the cheapest option."

    st.success(
        f"Recommended for {priority_label.lower()} priority: "
        f"{recommended_route['name']}. {result['recommendation_reason']}"
    )
    st.caption(f"Selected priority: {priority_label}")
    st.info(tradeoff)
    st.caption(
        "Illustrative sample estimates: time in minutes, distance in km, "
        "and cost in sample units. The recommended option is listed first."
    )
    st.table(route_rows)


def _render_india_route(result: dict[str, object]) -> None:
    st.markdown(f"**Source:** {result['origin_name']}")
    st.markdown(f"**Destination:** {result['destination_name']}")

    raw_duration = result.get("duration_seconds")
    if isinstance(raw_duration, (int, float)):
        duration_seconds = float(raw_duration)
    else:
        duration_seconds = _parse_duration_seconds(str(result.get("duration_text", "")))
    arrival_text, departure_text = _format_arrival_time(duration_seconds)

    distance_column, duration_column, arrival_column = st.columns(3)
    with distance_column:
        with st.container(border=True, key="metric-distance-box", height="stretch"):
            st.metric(
                "Distance between places",
                f"{result['distance_km']:.2f} km",
            )
    with duration_column:
        with st.container(border=True, key="metric-duration-box", height="stretch"):
            st.metric(
                "Estimated driving time",
                str(result["duration_text"]),
            )
    with arrival_column:
        with st.container(border=True, key="metric-arrival-box", height="stretch"):
            st.metric(
                "Estimated arrival time",
                arrival_text,
            )

    st.caption(
        f"Departure at {departure_text}. Distance and arrival time are based on "
        "OSRM driving road estimates without live traffic."
    )

    path = result["path"]
    center_lat = (float(result["origin_lat"]) + float(result["destination_lat"])) / 2
    center_lon = (float(result["origin_lon"]) + float(result["destination_lon"])) / 2
    zoom = _compute_map_zoom(path)

    markers = [
        {
            "role": "Source",
            "name": result["origin_name"],
            "lat": result["origin_lat"],
            "lon": result["origin_lon"],
            "color": [22, 163, 74, 240],
        },
        {
            "role": "Destination",
            "name": result["destination_name"],
            "lat": result["destination_lat"],
            "lon": result["destination_lon"],
            "color": [220, 38, 38, 240],
        },
    ]
    route_paths = [
        {
            "name": f"{result['origin_input']} to {result['destination_input']}",
            "path": path,
        }
    ]

    deck = pdk.Deck(
        map_style=None,
        initial_view_state=pdk.ViewState(
            latitude=center_lat,
            longitude=center_lon,
            zoom=zoom,
            pitch=0,
        ),
        layers=[
            pdk.Layer(
                "PathLayer",
                data=route_paths,
                get_path="path",
                get_color=[37, 99, 235, 220],
                get_width=5,
                width_scale=20,
                width_min_pixels=4,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                data=markers,
                get_position="[lon, lat]",
                get_fill_color="color",
                get_radius=600,
                radius_min_pixels=8,
                radius_max_pixels=14,
                pickable=True,
            ),
            pdk.Layer(
                "TextLayer",
                data=markers,
                get_position="[lon, lat]",
                get_text="role",
                get_size=15,
                get_color=[15, 23, 42, 255],
                get_pixel_offset=[0, -18],
            ),
        ],
        tooltip={"text": "{role}: {name}"},
    )
    st.pydeck_chart(
        deck,
        width="stretch",
        height=460,
        alt=(
            f"Map showing route from {result['origin_input']} to "
            f"{result['destination_input']} covering {result['distance_km']:.2f} km"
        ),
    )
    st.caption(
        "Map data and route directions are provided by OpenStreetMap Nominatim and OSRM."
    )

    directions = result.get("directions", [])
    if directions:
        with st.expander("Turn-by-turn directions", icon=":material/directions:"):
            st.table(
                directions,
                hide_index=True,
                height=280,
                alt=(
                    f"Turn-by-turn driving directions from {result['origin_input']} "
                    f"to {result['destination_input']}"
                ),
            )


def _apply_animated_background() -> None:
    """Apply animated pastel gradients to the page, dashboard buttons, and each content box."""
    st.html(
        """
        <style>
            @keyframes routewise-bg-shift {
                0% { background-position: 0% 50%; }
                50% { background-position: 100% 50%; }
                100% { background-position: 0% 50%; }
            }

            @keyframes routewise-box-wave {
                0% { background-position: 0% 0%; }
                50% { background-position: 100% 100%; }
                100% { background-position: 0% 0%; }
            }

            @keyframes routewise-box-pulse {
                0% { background-position: 100% 0%; }
                50% { background-position: 0% 100%; }
                100% { background-position: 100% 0%; }
            }

            .stApp {
                background: linear-gradient(
                    125deg,
                    #eef7ff,
                    #dbeafe,
                    #ede9fe,
                    #ccfbf1,
                    #eef7ff
                );
                background-size: 300% 300%;
                animation: routewise-bg-shift 14s ease infinite;
            }

            .stAppHeader {
                background: transparent;
            }

            .st-key-dashboard-box {
                background: linear-gradient(135deg, #f0f9ff, #e0f2fe, #f3e8ff, #f0f9ff);
                background-size: 280% 280%;
                animation: routewise-box-wave 12s ease infinite;
                border-radius: 14px;
            }

            .st-key-dash_btn_map button {
                background: linear-gradient(135deg, #dbeafe, #bfdbfe, #e0f2fe);
                background-size: 220% 220%;
                animation: routewise-box-pulse 7s ease infinite;
                color: #1e3a8a;
                border-color: #93c5fd;
                font-weight: 600;
            }

            .st-key-dash_btn_traffic button {
                background: linear-gradient(135deg, #fef3c7, #fed7aa, #fee2e2);
                background-size: 220% 220%;
                animation: routewise-box-wave 7s ease infinite;
                color: #7c2d12;
                border-color: #fdba74;
                font-weight: 600;
            }

            .st-key-dash_btn_search button {
                background: linear-gradient(135deg, #d1fae5, #ccfbf1, #dcfce7);
                background-size: 220% 220%;
                animation: routewise-box-pulse 8s ease infinite;
                color: #064e3b;
                border-color: #6ee7b7;
                font-weight: 600;
            }

            .st-key-dash_btn_smart_ai button {
                background: linear-gradient(135deg, #e0e7ff, #ede9fe, #dbeafe);
                background-size: 220% 220%;
                animation: routewise-box-wave 8s ease infinite;
                color: #312e81;
                border-color: #a5b4fc;
                font-weight: 600;
            }

            .st-key-dash_btn_assistant button {
                background: linear-gradient(135deg, #f3e8ff, #fae8ff, #ede9fe);
                background-size: 220% 220%;
                animation: routewise-box-pulse 9s ease infinite;
                color: #581c87;
                border-color: #d8b4fe;
                font-weight: 600;
            }

            .st-key-dash_btn_voice button {
                background: linear-gradient(135deg, #fce7f3, #ffe4e6, #fae8ff);
                background-size: 220% 220%;
                animation: routewise-box-wave 9s ease infinite;
                color: #831843;
                border-color: #f9a8d4;
                font-weight: 600;
            }

            .st-key-dash_btn_accident button {
                background: linear-gradient(135deg, #fee2e2, #ffedd5, #fef3c7);
                background-size: 220% 220%;
                animation: routewise-box-pulse 7.5s ease infinite;
                color: #7f1d1d;
                border-color: #fca5a5;
                font-weight: 600;
            }

            .st-key-route-planner-box {
                background: linear-gradient(135deg, #eff6ff, #dbeafe, #e0f2fe, #eff6ff);
                background-size: 260% 260%;
                animation: routewise-box-wave 11s ease infinite;
                border-radius: 14px;
            }

            .st-key-traffic-analyser-box {
                background: linear-gradient(135deg, #fff7ed, #fef3c7, #ffedd5, #fff7ed);
                background-size: 260% 260%;
                animation: routewise-box-pulse 11s ease infinite;
                border-radius: 14px;
            }

            .st-key-location-search-box {
                background: linear-gradient(135deg, #ecfdf5, #d1fae5, #ccfbf1, #ecfdf5);
                background-size: 260% 260%;
                animation: routewise-box-wave 10s ease infinite;
                border-radius: 14px;
            }

            .st-key-smart-ai-box {
                background: linear-gradient(135deg, #eef2ff, #e0e7ff, #ede9fe, #eef2ff);
                background-size: 260% 260%;
                animation: routewise-box-pulse 11s ease infinite;
                border-radius: 14px;
            }

            .st-key-voice-assistant-box {
                background: linear-gradient(135deg, #fdf2f8, #fce7f3, #ffe4e6, #fdf2f8);
                background-size: 260% 260%;
                animation: routewise-box-wave 10s ease infinite;
                border-radius: 14px;
            }

            .st-key-accident-risk-box {
                background: linear-gradient(135deg, #fff1f2, #ffe4e6, #ffedd5, #fff1f2);
                background-size: 260% 260%;
                animation: routewise-box-pulse 11s ease infinite;
                border-radius: 14px;
            }

            .st-key-accident-risk-card-1 {
                background: linear-gradient(135deg, #fef2f2, #fee2e2, #ffe4e6, #fef2f2);
                background-size: 240% 240%;
                animation: routewise-box-pulse 8s ease infinite;
                border-radius: 12px;
            }

            .st-key-accident-risk-card-2 {
                background: linear-gradient(135deg, #ecfdf5, #dcfce7, #d1fae5, #ecfdf5);
                background-size: 240% 240%;
                animation: routewise-box-wave 8.5s ease infinite;
                border-radius: 12px;
            }

            .st-key-accident-risk-card-3 {
                background: linear-gradient(135deg, #eff6ff, #e0f2fe, #dcfce7, #eff6ff);
                background-size: 240% 240%;
                animation: routewise-box-pulse 9s ease infinite;
                border-radius: 12px;
            }

            .st-key-accident-risk-card-4 {
                background: linear-gradient(135deg, #fffbeb, #fef3c7, #ffedd5, #fffbeb);
                background-size: 240% 240%;
                animation: routewise-box-wave 9.5s ease infinite;
                border-radius: 12px;
            }

            .st-key-traffic-route-card-1 {
                background: linear-gradient(135deg, #fef2f2, #fee2e2, #ffedd5, #fef2f2);
                background-size: 240% 240%;
                animation: routewise-box-pulse 8s ease infinite;
                border-radius: 12px;
            }

            .st-key-traffic-route-card-2 {
                background: linear-gradient(135deg, #eff6ff, #dbeafe, #e0f2fe, #eff6ff);
                background-size: 240% 240%;
                animation: routewise-box-wave 8.5s ease infinite;
                border-radius: 12px;
            }

            .st-key-traffic-route-card-3 {
                background: linear-gradient(135deg, #ecfdf5, #dcfce7, #d1fae5, #ecfdf5);
                background-size: 240% 240%;
                animation: routewise-box-pulse 9s ease infinite;
                border-radius: 12px;
            }

            .st-key-traffic-route-card-4 {
                background: linear-gradient(135deg, #fffbeb, #fef3c7, #ffedd5, #fffbeb);
                background-size: 240% 240%;
                animation: routewise-box-wave 9.5s ease infinite;
                border-radius: 12px;
            }

            .st-key-metric-distance-box {
                background: linear-gradient(135deg, #e0f2fe, #dbeafe, #e0e7ff, #e0f2fe);
                background-size: 240% 240%;
                animation: routewise-box-pulse 8s ease infinite;
                border-radius: 12px;
            }

            .st-key-metric-duration-box {
                background: linear-gradient(135deg, #dcfce7, #d1fae5, #ccfbf1, #dcfce7);
                background-size: 240% 240%;
                animation: routewise-box-wave 9s ease infinite;
                border-radius: 12px;
            }

            .st-key-metric-arrival-box {
                background: linear-gradient(135deg, #fef3c7, #ffedd5, #fce7f3, #fef3c7);
                background-size: 240% 240%;
                animation: routewise-box-pulse 10s ease infinite;
                border-radius: 12px;
            }

            .st-key-travel-assistant-box {
                background: linear-gradient(135deg, #f5f3ff, #ede9fe, #fae8ff, #f5f3ff);
                background-size: 260% 260%;
                animation: routewise-box-pulse 12s ease infinite;
                border-radius: 14px;
            }

            .st-key-about-routewise-box {
                background: linear-gradient(135deg, #ecfeff, #ccfbf1, #e0f2fe, #ecfeff);
                background-size: 260% 260%;
                animation: routewise-box-wave 13s ease infinite;
                border-radius: 14px;
            }

            @media (prefers-reduced-motion: reduce) {
                .stApp,
                .st-key-dashboard-box,
                .st-key-dash_btn_map button,
                .st-key-dash_btn_traffic button,
                .st-key-dash_btn_search button,
                .st-key-dash_btn_smart_ai button,
                .st-key-dash_btn_assistant button,
                .st-key-dash_btn_voice button,
                .st-key-dash_btn_accident button,
                .st-key-route-planner-box,
                .st-key-traffic-analyser-box,
                .st-key-location-search-box,
                .st-key-smart-ai-box,
                .st-key-voice-assistant-box,
                .st-key-accident-risk-box,
                .st-key-accident-risk-card-1,
                .st-key-accident-risk-card-2,
                .st-key-accident-risk-card-3,
                .st-key-accident-risk-card-4,
                .st-key-traffic-route-card-1,
                .st-key-traffic-route-card-2,
                .st-key-traffic-route-card-3,
                .st-key-traffic-route-card-4,
                .st-key-metric-distance-box,
                .st-key-metric-duration-box,
                .st-key-metric-arrival-box,
                .st-key-travel-assistant-box,
                .st-key-about-routewise-box {
                    animation: none;
                }
            }
        </style>
        """
    )


def _set_location_field(field_key: str, value: str) -> None:
    """Update origin or destination input before rerun via button callback."""
    st.session_state[field_key] = value
    st.session_state.pop("india_route_result", None)
    st.session_state.pop("traffic_bundle", None)
    st.session_state.pop("smart_ai_explanation", None)


def _render_four_routes_map(
    origin_input: str,
    destination_input: str,
    routes: list[dict[str, object]],
    recommended_route_number: int,
) -> None:
    """Render all 4 alternative routes on a single color-coded pydeck map."""
    first = routes[0]
    all_points = [pt for route in routes for pt in route["path"]]
    center_lat = (float(first["origin_lat"]) + float(first["destination_lat"])) / 2.0
    center_lon = (float(first["origin_lon"]) + float(first["destination_lon"])) / 2.0
    zoom = _compute_map_zoom(all_points)

    route_paths = [
        {
            "name": (
                f"{route['route_label']} ({route['traffic_level']} traffic, "
                f"{route['distance_km']:.2f} km)"
            ),
            "path": route["path"],
            "color": route["traffic_color"],
            "width": 7 if route["route_number"] == recommended_route_number else 4,
        }
        for route in routes
    ]
    markers = [
        {
            "role": "Source",
            "name": first["origin_name"],
            "lat": first["origin_lat"],
            "lon": first["origin_lon"],
            "color": [22, 163, 74, 240],
        },
        {
            "role": "Destination",
            "name": first["destination_name"],
            "lat": first["destination_lat"],
            "lon": first["destination_lon"],
            "color": [220, 38, 38, 240],
        },
    ]

    deck = pdk.Deck(
        map_style=None,
        initial_view_state=pdk.ViewState(
            latitude=center_lat,
            longitude=center_lon,
            zoom=zoom,
            pitch=0,
        ),
        layers=[
            pdk.Layer(
                "PathLayer",
                data=route_paths,
                get_path="path",
                get_color="color",
                get_width="width",
                width_scale=20,
                width_min_pixels=4,
                pickable=True,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                data=markers,
                get_position="[lon, lat]",
                get_fill_color="color",
                get_radius=600,
                radius_min_pixels=8,
                radius_max_pixels=14,
                pickable=True,
            ),
            pdk.Layer(
                "TextLayer",
                data=markers,
                get_position="[lon, lat]",
                get_text="role",
                get_size=15,
                get_color=[15, 23, 42, 255],
                get_pixel_offset=[0, -18],
            ),
        ],
        tooltip={"text": "{name}"},
    )
    st.pydeck_chart(
        deck,
        width="stretch",
        height=420,
        alt=(
            f"Map comparing up to 4 alternative routes from {origin_input} to "
            f"{destination_input} color-coded by simulated traffic"
        ),
    )
    st.caption(
        "Map colors: Red = Heavy traffic, Orange = Moderate, Blue = Light, Green = Clear. "
        "Traffic levels are simulated prototype estimates for route comparison."
    )


def _ensure_traffic_bundle(origin: str, destination: str) -> dict[str, object] | None:
    """Return matching traffic_bundle, fetching 4 routes if not yet loaded."""
    bundle = st.session_state.get("traffic_bundle")
    if (
        bundle is not None
        and (
            bundle["origin_input"] != origin.strip()
            or bundle["destination_input"] != destination.strip()
        )
    ):
        st.session_state.pop("traffic_bundle", None)
        st.session_state.pop("smart_ai_explanation", None)
        bundle = None

    if bundle is None:
        bundle = _fetch_four_india_routes(origin, destination)
        st.session_state["traffic_bundle"] = bundle
        st.session_state.pop("smart_ai_explanation", None)
    return bundle


def _get_or_analyze_traffic(
    origin: str,
    destination: str,
    heavy_route_one: bool,
) -> dict[str, object] | None:
    """Return cached 4-route traffic analysis matching current inputs, or None."""
    bundle = st.session_state.get("traffic_bundle")
    if (
        bundle is not None
        and (
            bundle["origin_input"] != origin.strip()
            or bundle["destination_input"] != destination.strip()
        )
    ):
        st.session_state.pop("traffic_bundle", None)
        st.session_state.pop("smart_ai_explanation", None)
        return None
    if bundle is None:
        return None
    return backend.analyze_traffic_routes(
        bundle["raw_routes"],
        heavy_route_one=heavy_route_one,
    )


def _render_all_routes_recommendation(
    origin: str,
    destination: str,
    analysis: dict[str, object],
) -> None:
    """Render all 4 routes from source to destination on the map and highlight one recommended route."""
    recommended = analysis["recommended_route"]
    rec_duration = _format_duration(float(recommended["traffic_duration_seconds"]))
    rec_eta, departure_text = _format_arrival_time(float(recommended["traffic_duration_seconds"]))

    st.success(
        f"Recommended route: **{recommended['route_label']}** "
        f"({recommended['traffic_level']} traffic, {recommended['distance_km']:.2f} km, "
        f"{rec_duration}, arrives around {rec_eta}).",
        icon=":material/verified:",
    )

    m1, m2, m3 = st.columns(3)
    with m1:
        with st.container(border=True, key="metric-distance-box", height="stretch"):
            st.metric("Recommended distance", f"{recommended['distance_km']:.2f} km")
    with m2:
        with st.container(border=True, key="metric-duration-box", height="stretch"):
            st.metric("Estimated driving time", rec_duration)
    with m3:
        with st.container(border=True, key="metric-arrival-box", height="stretch"):
            st.metric("Estimated arrival time", rec_eta)

    st.caption(
        f"Departure at {departure_text}. Showing all {len(analysis['routes'])} routes from "
        f"{origin.strip()} to {destination.strip()} with {recommended['route_label']} highlighted."
    )

    _render_four_routes_map(
        origin.strip(),
        destination.strip(),
        analysis["routes"],
        int(recommended["route_number"]),
    )

    directions = recommended.get("directions", [])
    if directions:
        with st.expander(
            f"Turn-by-turn directions ({recommended['route_label']})",
            icon=":material/directions:",
        ):
            st.table(
                directions,
                hide_index=True,
                height=260,
                alt=f"Turn-by-turn driving directions for {recommended['route_label']}",
            )


def _render_traffic_analyser(
    origin: str,
    destination: str,
    *,
    auto_run: bool = False,
) -> None:
    """Display 4 shortest routes and switch automatically away from heavy traffic."""
    with st.container(border=True, key="traffic-analyser-box"):
        st.subheader("Traffic analyser — 4 best shortest routes", icon=":material/traffic:")
        st.caption(
            "Compares up to 4 shortest routes. If Route 1 has heavy simulated traffic, "
            "ROUTEWISE automatically recommends Route 2 or the traffic-free alternative."
        )

        heavy_route_one = st.toggle(
            "Simulate heavy traffic on Route 1",
            value=True,
            key="simulate_heavy_route_one",
        )

        analyze_clicked = st.button(
            "Analyze Traffic Routes",
            icon=":material/alt_route:",
            key="run_traffic_analyser",
        )

        analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
        if analyze_clicked or (auto_run and analysis is None):
            try:
                with st.spinner("Fetching 4 shortest routes and analyzing traffic..."):
                    _ensure_traffic_bundle(origin, destination)
                    analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
            except (ValueError, RuntimeError) as error:
                st.session_state.pop("traffic_bundle", None)
                st.error(str(error))
                return

        if analysis is None:
            st.info(
                "Click 'Analyze Traffic Routes' above to compare 4 routes with "
                "color-coded simulated traffic status and automatic detour recommendation."
            )
            return

        recommended = analysis["recommended_route"]
        if analysis["switched_from_route_one"]:
            st.warning(analysis["switch_reason"], icon=":material/warning:")
        else:
            st.success(analysis["switch_reason"], icon=":material/check_circle:")

        routes = analysis["routes"]
        cols = st.columns(2)
        for index, route in enumerate(routes):
            card_key = f"traffic-route-card-{route['route_number']}"
            duration_label = _format_duration(float(route["traffic_duration_seconds"]))
            eta_label, _ = _format_arrival_time(float(route["traffic_duration_seconds"]))
            is_best = route["route_number"] == recommended["route_number"]

            with cols[index % 2]:
                with st.container(border=True, key=card_key, height="stretch"):
                    title_suffix = " — :green-badge[Recommended]" if is_best else ""
                    st.markdown(f"**{route['route_label']}** {route['traffic_badge']}{title_suffix}")
                    st.metric(
                        f"{route['route_label']} distance",
                        f"{route['distance_km']:.2f} km",
                    )
                    st.caption(
                        f"Traffic-adjusted time: {duration_label} | Arrival: {eta_label} | "
                        f"Road quality: {route['road_quality_score']}/10 | Safety: {route['safety_score']}/10"
                    )

        _render_four_routes_map(
            origin.strip(),
            destination.strip(),
            routes,
            int(recommended["route_number"]),
        )


def _render_location_search(*, auto_run: bool = False) -> None:
    """Search places in India by name, address, or landmark and display on a map."""
    with st.container(border=True, key="location-search-box"):
        st.subheader("Location search", icon=":material/search:")
        st.caption("Search places in India by name, street address, or landmark.")

        query_col, button_col = st.columns([3, 1], vertical_alignment="bottom")
        with query_col:
            search_query = st.text_input(
                "Place name, address, or landmark",
                placeholder="e.g., Kempegowda Airport, Charminar, MG Road Bengaluru",
                key="location_search_query",
            )
        with button_col:
            search_clicked = st.button(
                "Search Location",
                icon=":material/place:",
                key="run_location_search",
                width="stretch",
            )

        if search_clicked or (auto_run and search_query.strip()):
            try:
                with st.spinner("Searching matching locations in India..."):
                    st.session_state["location_search_results"] = _search_india_locations(
                        search_query,
                        limit=5,
                    )
            except (ValueError, RuntimeError) as error:
                st.session_state.pop("location_search_results", None)
                st.error(str(error))

        results = st.session_state.get("location_search_results")
        if results is None:
            st.info("Enter a place name, address, or landmark above and click 'Search Location'.")
            return
        if not results:
            st.warning("No matching locations found in India. Try adding a city or state name.")
            return

        avg_lat = sum(float(item["lat"]) for item in results) / len(results)
        avg_lon = sum(float(item["lon"]) for item in results) / len(results)
        pin_data = [
            {
                "name": item["short_name"],
                "address": item["display_name"],
                "lat": float(item["lat"]),
                "lon": float(item["lon"]),
            }
            for item in results
        ]
        st.pydeck_chart(
            pdk.Deck(
                map_style=None,
                initial_view_state=pdk.ViewState(
                    latitude=avg_lat,
                    longitude=avg_lon,
                    zoom=10.5 if len(results) == 1 else 6.5,
                    pitch=0,
                ),
                layers=[
                    pdk.Layer(
                        "ScatterplotLayer",
                        data=pin_data,
                        get_position="[lon, lat]",
                        get_fill_color=[16, 185, 129, 230],
                        get_radius=800,
                        radius_min_pixels=8,
                        radius_max_pixels=15,
                        pickable=True,
                    ),
                ],
                tooltip={"text": "{name}\n{address}"},
            ),
            width="stretch",
            height=280,
            alt="Map displaying searched locations in India",
        )

        for idx, item in enumerate(results):
            with st.container(border=True, key=f"search-result-card-{idx}"):
                st.markdown(f"**{item['short_name']}** :blue-badge[{item['place_type']}]")
                st.caption(
                    f"{item['display_name']} "
                    f"(Lat: {item['lat']:.4f}, Lon: {item['lon']:.4f})"
                )
                src_col, dst_col = st.columns(2)
                with src_col:
                    st.button(
                        "Set as Source",
                        icon=":material/trip_origin:",
                        key=f"set_src_{idx}",
                        width="stretch",
                        on_click=_set_location_field,
                        args=("india_origin", str(item["display_name"])),
                    )
                with dst_col:
                    st.button(
                        "Set as Destination",
                        icon=":material/flag:",
                        key=f"set_dst_{idx}",
                        width="stretch",
                        on_click=_set_location_field,
                        args=("india_destination", str(item["display_name"])),
                    )


def _render_ai_smart_recommendation(
    origin: str,
    destination: str,
    *,
    auto_run: bool = False,
) -> None:
    """Analyze routes across distance, travel time, traffic, road quality, and safety."""
    with st.container(border=True, key="smart-ai-box"):
        st.subheader("AI-based smart route recommendation", icon=":material/psychology:")
        st.caption(
            "Analyzes multiple routes across Distance, Travel time, Traffic, Road quality, "
            "and Safety, and calculates distance and arrival time to reach the destination."
        )

        heavy_route_one = bool(st.session_state.get("simulate_heavy_route_one", True))

        smart_clicked = st.button(
            "Suggest AI Smart Route",
            icon=":material/auto_awesome:",
            key="run_smart_ai_analysis",
        )

        analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
        if smart_clicked or (auto_run and analysis is None):
            try:
                with st.spinner("Analyzing multiple routes across 5 criteria..."):
                    _ensure_traffic_bundle(origin, destination)
                    analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
            except (ValueError, RuntimeError) as error:
                st.session_state.pop("traffic_bundle", None)
                st.error(str(error))
                return

        if analysis is None:
            st.info(
                "Click 'Suggest AI Smart Route' to score up to 4 routes across "
                "Distance, Travel time, Traffic, Road quality, and Safety."
            )
            return

        smart_result = backend.recommend_smart_route(analysis["routes"])
        winner = smart_result["recommended_route"]
        eta_text, departure_text = _format_arrival_time(float(winner["traffic_duration_seconds"]))
        travel_time_text = _format_duration(float(winner["traffic_duration_seconds"]))

        st.success(smart_result["summary_reason"], icon=":material/verified:")

        m1, m2, m3 = st.columns(3)
        with m1:
            with st.container(border=True, key="metric-distance-box", height="stretch"):
                st.metric("Recommended distance", f"{winner['distance_km']:.2f} km")
        with m2:
            with st.container(border=True, key="metric-duration-box", height="stretch"):
                st.metric("Time to reach", travel_time_text)
        with m3:
            with st.container(border=True, key="metric-arrival-box", height="stretch"):
                st.metric("Arrival time (ETA)", eta_text)

        st.caption(
            f"Departure at {departure_text}. Traffic, road quality, and safety scores are "
            "illustrative prototype estimates derived from route geometry."
        )

        table_rows = [
            {
                "Route": route["route_label"],
                "Distance": f"{route['distance_km']:.2f} km",
                "Travel time": _format_duration(float(route["traffic_duration_seconds"])),
                "Traffic": str(route["traffic_level"]),
                "Road quality": f"{route['road_quality_score']}/10",
                "Safety": f"{route['safety_score']}/10",
                "Smart score": f"{route['smart_score']}/100",
            }
            for route in smart_result["ranked_routes"]
        ]
        st.table(
            table_rows,
            hide_index=True,
            alt="Multi-criteria route comparison scored by distance, travel time, traffic, road quality, and safety",
        )

        if st.button(
            "Explain recommendation with Gemini AI",
            icon=":material/smart_toy:",
            key="explain_smart_route_gemini",
        ):
            try:
                with st.spinner("Generating Gemini AI explanation..."):
                    st.session_state["smart_ai_explanation"] = ai.explain_smart_route_recommendation(
                        origin,
                        destination,
                        smart_result,
                    )
            except (ai.AIConfigurationError, ai.AIProviderError, ValueError) as error:
                st.session_state.pop("smart_ai_explanation", None)
                st.error(str(error))

        ai_explanation = st.session_state.get("smart_ai_explanation")
        if ai_explanation:
            st.info(ai_explanation, icon=":material/smart_toy:")


def _render_voice_assistant(
    origin: str,
    destination: str,
    *,
    auto_run: bool = False,
    auto_speak: bool = False,
) -> None:
    """Speak traffic status, alternative routes, distance, and ETA using Web Speech API."""
    with st.container(border=True, key="voice-assistant-box"):
        st.subheader("Voice traffic assistant", icon=":material/record_voice_over:")
        st.caption("Speaks the current traffic status between source and destination, best alternative route, distance, and arrival time.")

        heavy_route_one = bool(st.session_state.get("simulate_heavy_route_one", True))
        analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
        refresh_clicked = st.button(
            "Refresh Traffic Voice Report",
            icon=":material/refresh:",
            key="load_voice_traffic_data",
        )

        if refresh_clicked or (auto_run and analysis is None):
            try:
                with st.spinner("Loading traffic status between source and destination..."):
                    _ensure_traffic_bundle(origin, destination)
                    analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
            except (ValueError, RuntimeError) as error:
                st.error(str(error))

        smart_result = (
            backend.recommend_smart_route(analysis["routes"])
            if analysis is not None
            else None
        )
        india_route = st.session_state.get("india_route_result")

        briefing = _build_voice_traffic_briefing(
            origin,
            destination,
            analysis,
            smart_result,
            india_route,
        )

        with st.container(border=True, key="voice-transcript-card"):
            st.markdown("**Voice briefing script**")
            st.write(briefing)

        safe_briefing_js = json.dumps(briefing).replace("</", "<\\/")
        auto_speak_js = "true" if (auto_speak or refresh_clicked) else "false"
        st.html(
            f"""
            <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:4px;">
                <button id="rw-speak-btn" type="button"
                    style="background:linear-gradient(135deg,#ec4899,#f43f5e); color:#fff; border:none; padding:9px 16px; border-radius:10px; font-weight:600; cursor:pointer;">
                    Speak Traffic Report
                </button>
                <button id="rw-stop-btn" type="button"
                    style="background:#fff1f2; color:#881337; border:1px solid #fda4af; padding:9px 14px; border-radius:10px; font-weight:600; cursor:pointer;">
                    Stop Voice
                </button>
                <span id="rw-voice-status" style="color:#4b5563; font-size:0.9rem;">
                    Click Speak Traffic Report to hear the traffic update.
                </span>
            </div>
            <script>
                (function() {{
                    const speakBtn = document.getElementById("rw-speak-btn");
                    const stopBtn = document.getElementById("rw-stop-btn");
                    const statusEl = document.getElementById("rw-voice-status");
                    const text = {safe_briefing_js};
                    const autoSpeak = {auto_speak_js};

                    if (!speakBtn || !stopBtn || !statusEl) return;

                    function playVoice() {{
                        if (!("speechSynthesis" in window)) {{
                            statusEl.textContent = "Speech synthesis is not supported in this browser.";
                            return;
                        }}
                        window.speechSynthesis.cancel();
                        const utterance = new SpeechSynthesisUtterance(text);
                        utterance.rate = 1.0;
                        utterance.pitch = 1.0;
                        utterance.onstart = function() {{
                            statusEl.textContent = "Speaking traffic update...";
                        }};
                        utterance.onend = function() {{
                            statusEl.textContent = "Briefing finished.";
                        }};
                        utterance.onerror = function() {{
                            statusEl.textContent = "Click Speak Traffic Report to hear audio.";
                        }};
                        window.speechSynthesis.speak(utterance);
                    }}

                    speakBtn.addEventListener("click", playVoice);

                    stopBtn.addEventListener("click", function() {{
                        if ("speechSynthesis" in window) {{
                            window.speechSynthesis.cancel();
                        }}
                        statusEl.textContent = "Voice stopped.";
                    }});

                    if (autoSpeak) {{
                        playVoice();
                    }}
                }})();
            </script>
            """,
            unsafe_allow_javascript=True,
        )


def _build_active_route_context(origin: str, destination: str) -> str | None:
    """Format active route/traffic data as context for the Traffic Assistant."""
    heavy_route_one = bool(st.session_state.get("simulate_heavy_route_one", True))
    analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
    if analysis is not None:
        lines = [
            f"Journey: {origin.strip()} to {destination.strip()}",
            f"Traffic summary: {analysis['switch_reason']}",
        ]
        for route in analysis["routes"]:
            dur = _format_duration(float(route["traffic_duration_seconds"]))
            lines.append(
                f"- {route['route_label']}: {route['distance_km']:.2f} km, {dur}, "
                f"traffic={route['traffic_level']}, road_quality={route['road_quality_score']}/10, "
                f"safety={route['safety_score']}/10"
            )
        return "\n".join(lines)

    india_route = st.session_state.get("india_route_result")
    if india_route is not None:
        return (
            f"Journey: {india_route['origin_input']} to {india_route['destination_input']}\n"
            f"Distance: {india_route['distance_km']:.2f} km, Estimated driving time: {india_route['duration_text']}"
        )
    return None


def _render_travel_assistant(
    chat_id: str,
    origin: str = INDIA_DEFAULT_ORIGIN,
    destination: str = INDIA_DEFAULT_DESTINATION,
) -> None:
    """Render the grounded travel & traffic assistant chat panel."""
    with st.container(border=True, key="travel-assistant-box"):
        st.subheader("Travel & traffic assistant", icon=":material/forum:")
        st.caption("Ask any question about routes, traffic alternatives, or the supplied travel documents.")
        st.caption("Do not enter personal or sensitive information.")

        quick_question: str | None = None
        q_col1, q_col2, q_col3 = st.columns(3)
        with q_col1:
            if st.button("Which route is traffic-free?", key="qa_traffic_free", width="stretch"):
                quick_question = (
                    f"Between {origin.strip()} and {destination.strip()}, which route is "
                    "traffic-free or has the lightest traffic?"
                )
        with q_col2:
            if st.button("Why avoid Route 1?", key="qa_avoid_r1", width="stretch"):
                quick_question = "Why should I switch away from Route 1 if it has heavy traffic?"
        with q_col3:
            if st.button("Distance & arrival time?", key="qa_eta", width="stretch"):
                quick_question = (
                    f"What is the distance and estimated travel time from {origin.strip()} "
                    f"to {destination.strip()}?"
                )

        try:
            messages = backend.load_messages(chat_id)
        except (ValueError, sqlite3.Error):
            st.error("Chat history is unavailable from the local database.")
            messages = []

        if not messages:
            st.info("No messages in this chat yet.")
        else:
            for message in messages:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])

        typed_question = st.chat_input("Ask a travel or traffic question")
        question = typed_question or quick_question
        if question:
            route_context = _build_active_route_context(origin, destination)
            try:
                with st.spinner("Checking route and travel information..."):
                    if route_context:
                        backend.submit_chat_message(chat_id, question, route_context=route_context)
                    else:
                        backend.submit_chat_message(chat_id, question)
            except ai.AIConfigurationError as error:
                st.error(str(error))
                st.caption("Your message was not saved. Configure Gemini and try again.")
            except ai.AIProviderError as error:
                st.error(str(error))
                st.caption("Your message was not saved. Please try again later.")
            except ValueError as error:
                st.error(str(error))
            except sqlite3.Error:
                st.error("The chat could not be saved because the local database is unavailable.")
            else:
                st.rerun()


def _render_accident_risk_map(
    origin_input: str,
    destination_input: str,
    routes: list[dict[str, object]],
    safest_route_number: int,
) -> None:
    """Render all 4 routes color-coded by predicted accident risk."""
    first = routes[0]
    all_points = [pt for route in routes for pt in route["path"]]
    center_lat = (float(first["origin_lat"]) + float(first["destination_lat"])) / 2.0
    center_lon = (float(first["origin_lon"]) + float(first["destination_lon"])) / 2.0
    zoom = _compute_map_zoom(all_points)

    route_paths = [
        {
            "name": (
                f"{route['route_label']} ({route['risk_level']} risk: "
                f"{route['accident_risk_percent']}%, {route['distance_km']:.2f} km)"
            ),
            "path": route["path"],
            "color": route["risk_color"],
            "width": 7 if route["route_number"] == safest_route_number else 4,
        }
        for route in routes
    ]
    markers = [
        {
            "role": "Source",
            "name": first["origin_name"],
            "lat": first["origin_lat"],
            "lon": first["origin_lon"],
            "color": [22, 163, 74, 240],
        },
        {
            "role": "Destination",
            "name": first["destination_name"],
            "lat": first["destination_lat"],
            "lon": first["destination_lon"],
            "color": [220, 38, 38, 240],
        },
    ]

    deck = pdk.Deck(
        map_style=None,
        initial_view_state=pdk.ViewState(
            latitude=center_lat,
            longitude=center_lon,
            zoom=zoom,
            pitch=0,
        ),
        layers=[
            pdk.Layer(
                "PathLayer",
                data=route_paths,
                get_path="path",
                get_color="color",
                get_width="width",
                width_scale=20,
                width_min_pixels=4,
                pickable=True,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                data=markers,
                get_position="[lon, lat]",
                get_fill_color="color",
                get_radius=600,
                radius_min_pixels=8,
                radius_max_pixels=14,
                pickable=True,
            ),
            pdk.Layer(
                "TextLayer",
                data=markers,
                get_position="[lon, lat]",
                get_text="role",
                get_size=15,
                get_color=[15, 23, 42, 255],
                get_pixel_offset=[0, -18],
            ),
        ],
        tooltip={"text": "{name}"},
    )
    st.pydeck_chart(
        deck,
        width="stretch",
        height=380,
        alt=(
            f"Accident risk map for 4 alternative routes from {origin_input} to "
            f"{destination_input}"
        ),
    )
    st.caption(
        "Risk map colors: Green = Low predicted risk, Orange = Moderate risk, Red = High risk. "
        "Estimates are illustrative heuristics based on turns, traffic, weather, and time of day—not real-time incident feeds."
    )


def _render_accident_risk_prediction(
    origin: str,
    destination: str,
    *,
    auto_run: bool = False,
) -> None:
    """Predict illustrative accident risk per route and suggest a safer alternative."""
    with st.container(border=True, key="accident-risk-box"):
        st.subheader("Accident risk prediction & safer routes", icon=":material/health_and_safety:")
        st.caption(
            "Estimates route accident risk from junction/turn density, congestion, road quality, "
            "weather, and time of day, and suggests a safer alternative route when risk is elevated."
        )

        cond_col1, cond_col2 = st.columns(2)
        with cond_col1:
            weather = st.selectbox(
                "Weather condition",
                options=("Clear", "Rain", "Fog / Low Visibility"),
                key="accident_weather",
            )
        with cond_col2:
            time_of_day = st.selectbox(
                "Time of day",
                options=("Daytime", "Evening Peak", "Late Night"),
                key="accident_time_of_day",
            )

        predict_clicked = st.button(
            "Predict Accident Risk",
            icon=":material/shield:",
            key="run_accident_risk",
        )

        heavy_route_one = bool(st.session_state.get("simulate_heavy_route_one", True))
        analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
        if predict_clicked or (auto_run and analysis is None):
            try:
                with st.spinner("Evaluating accident risk across 4 alternative routes..."):
                    _ensure_traffic_bundle(origin, destination)
                    analysis = _get_or_analyze_traffic(origin, destination, heavy_route_one)
            except (ValueError, RuntimeError) as error:
                st.session_state.pop("traffic_bundle", None)
                st.error(str(error))
                return

        if analysis is None:
            st.info("Click 'Predict Accident Risk' to evaluate all 4 routes and see safer alternatives.")
            return

        risk_report = backend.predict_route_accident_risk(
            analysis["routes"],
            weather=weather,
            time_of_day=time_of_day,
        )
        safest = risk_report["recommended_safe_route"]
        safe_duration = _format_duration(float(safest["traffic_duration_seconds"]))
        safe_eta, _ = _format_arrival_time(float(safest["traffic_duration_seconds"]))

        if risk_report["suggest_alternative"]:
            st.warning(risk_report["suggestion_reason"], icon=":material/warning:")
        else:
            st.success(risk_report["suggestion_reason"], icon=":material/verified_user:")

        s_col1, s_col2, s_col3 = st.columns(3)
        with s_col1:
            with st.container(border=True, key="metric-distance-box", height="stretch"):
                st.metric("Safer route distance", f"{safest['distance_km']:.2f} km")
        with s_col2:
            with st.container(border=True, key="metric-duration-box", height="stretch"):
                st.metric("Estimated driving time", safe_duration)
        with s_col3:
            with st.container(border=True, key="metric-arrival-box", height="stretch"):
                st.metric("Estimated arrival time", safe_eta)

        routes = risk_report["routes"]
        cols = st.columns(2)
        for index, route in enumerate(routes):
            card_key = f"accident-risk-card-{route['route_number']}"
            is_safest = route["route_number"] == safest["route_number"]
            route_duration = _format_duration(float(route["traffic_duration_seconds"]))
            route_eta, _ = _format_arrival_time(float(route["traffic_duration_seconds"]))
            factors_text = ", ".join(route["risk_factors"])

            with cols[index % 2]:
                with st.container(border=True, key=card_key, height="stretch"):
                    safer_badge = " — :green-badge[Safer alternative]" if is_safest else ""
                    st.markdown(f"**{route['route_label']}** {route['risk_badge']}{safer_badge}")
                    st.metric(
                        f"{route['route_label']} predicted risk",
                        f"{route['accident_risk_percent']}%",
                    )
                    st.caption(
                        f"Factors: {factors_text} | {route['distance_km']:.2f} km, "
                        f"{route_duration} (ETA {route_eta})"
                    )

        _render_accident_risk_map(
            origin.strip(),
            destination.strip(),
            routes,
            int(safest["route_number"]),
        )


def _render_about_routewise() -> None:
    """Display an overview of ROUTEWISE, its main features, and advantages."""
    with st.container(border=True, key="about-routewise-box"):
        st.subheader("About ROUTEWISE", icon=":material/info:")
        st.write(
            "ROUTEWISE is a smart city and India route-planning prototype combining "
            "multi-route traffic analysis, accident risk prediction, AI smart recommendations, "
            "voice briefings, and interactive mapping."
        )

        st.markdown("#### :material/star: Main features")
        st.markdown(
            "- **Show Map & ETA:** Displays all routes from source to destination, highlights "
            "one recommended route, and shows distance, driving time, and arrival time.\n"
            "- **Traffic Analyser (4 routes):** Compares 4 shortest routes and switches to "
            "Route 2 (or the clearest traffic-free route) when Route 1 has heavy traffic.\n"
            "- **Accident Risk Prediction:** Evaluates route turns, congestion, weather, and "
            "time of day to predict risk and suggest safer alternative routes.\n"
            "- **Location Search:** Searches places across India by name, address, or landmark.\n"
            "- **AI Smart Route:** Scores routes on Distance, Travel time, Traffic, Road quality, and Safety.\n"
            "- **Traffic & Voice Assistant:** Answers travel doubts in chat and speaks traffic updates aloud."
        )

        st.markdown("#### :material/thumb_up: Advantages")
        st.markdown(
            "- **All-in-one dashboard:** Switch effortlessly between Map, Traffic Analyser, "
            "Location Search, AI Recommendation, Chat, and Voice on one screen.\n"
            "- **Privacy-friendly:** No account or sign-in required; chats stay anonymous in SQLite.\n"
            "- **Transparent estimates:** Uses OpenStreetMap/OSRM road paths and clearly labels "
            "simulated traffic, road-quality, and safety prototype values."
        )


def main() -> None:
    st.set_page_config(
        page_title="ROUTEWISE",
        page_icon=":material/route:",
        layout="wide",
    )
    _apply_animated_background()

    st.session_state.setdefault("active_view", "map")

    chat_id = _get_chat_id()
    if st.sidebar.button("Start a new chat"):
        st.session_state.pop("chat_id", None)
        st.query_params.clear()
        st.rerun()

    app_column, about_column = st.columns([2, 1], gap="large")

    with app_column:
        st.title("ROUTEWISE")
        st.caption("Smart route dashboard, 4-route traffic analyser, AI recommendation, and voice assistant.")

        auto_trigger_view: str | None = None
        with st.container(border=True, key="dashboard-box"):
            st.subheader("Dashboard", icon=":material/dashboard:")
            row1_col1, row1_col2, row1_col3, row1_col4 = st.columns(4)
            with row1_col1:
                if st.button("Show Map", icon=":material/map:", key="dash_btn_map", width="stretch"):
                    st.session_state["active_view"] = "map"
                    auto_trigger_view = "map"
            with row1_col2:
                if st.button("Traffic Analyser", icon=":material/traffic:", key="dash_btn_traffic", width="stretch"):
                    st.session_state["active_view"] = "traffic"
                    auto_trigger_view = "traffic"
            with row1_col3:
                if st.button("Location Search", icon=":material/search:", key="dash_btn_search", width="stretch"):
                    st.session_state["active_view"] = "search"
                    auto_trigger_view = "search"
            with row1_col4:
                if st.button("AI Smart Route", icon=":material/psychology:", key="dash_btn_smart_ai", width="stretch"):
                    st.session_state["active_view"] = "smart_ai"
                    auto_trigger_view = "smart_ai"

            row2_col1, row2_col2, row2_col3 = st.columns(3)
            with row2_col1:
                if st.button("Accident Risk", icon=":material/health_and_safety:", key="dash_btn_accident", width="stretch"):
                    st.session_state["active_view"] = "accident"
                    auto_trigger_view = "accident"
            with row2_col2:
                if st.button("Traffic Assistant", icon=":material/forum:", key="dash_btn_assistant", width="stretch"):
                    st.session_state["active_view"] = "assistant"
                    auto_trigger_view = "assistant"
            with row2_col3:
                if st.button("Voice Assistant", icon=":material/record_voice_over:", key="dash_btn_voice", width="stretch"):
                    st.session_state["active_view"] = "voice"
                    auto_trigger_view = "voice"

        with st.container(border=True, key="route-planner-box"):
            st.subheader("India route map and directions", icon=":material/map:")
            st.caption("Find routes, turn-by-turn directions, and distance in kilometers between any two places in India.")
            india_origin_col, india_destination_col = st.columns(2)
            with india_origin_col:
                india_origin = st.text_input(
                    "Source place (India)",
                    value=INDIA_DEFAULT_ORIGIN,
                    placeholder="e.g., Bengaluru, Karnataka",
                    key="india_origin",
                )
            with india_destination_col:
                india_destination = st.text_input(
                    "Destination place (India)",
                    value=INDIA_DEFAULT_DESTINATION,
                    placeholder="e.g., Mysuru, Karnataka",
                    key="india_destination",
                )

            btn_col1, btn_col2 = st.columns(2)
            with btn_col1:
                show_single_clicked = st.button(
                    "Show route on map",
                    icon=":material/directions:",
                    key="show_india_route",
                    width="stretch",
                )
            with btn_col2:
                show_all_clicked = st.button(
                    "Show All Routes on Map",
                    icon=":material/alt_route:",
                    key="show_all_routes_btn",
                    width="stretch",
                )

            if show_single_clicked:
                st.session_state["active_view"] = "map"
                try:
                    with st.spinner("Finding places in India and calculating route..."):
                        st.session_state["india_route_result"] = _calculate_india_route(
                            india_origin,
                            india_destination,
                        )
                except (ValueError, RuntimeError) as error:
                    st.session_state.pop("india_route_result", None)
                    st.error(str(error))

            if show_all_clicked or auto_trigger_view == "map":
                st.session_state["active_view"] = "map"
                try:
                    with st.spinner("Loading all routes from source to destination..."):
                        _ensure_traffic_bundle(india_origin, india_destination)
                except (ValueError, RuntimeError) as error:
                    st.session_state.pop("traffic_bundle", None)
                    st.error(str(error))

            active_view = st.session_state.get("active_view", "map")
            if active_view == "map":
                heavy_route_one = bool(st.session_state.get("simulate_heavy_route_one", True))
                all_routes_analysis = _get_or_analyze_traffic(
                    india_origin,
                    india_destination,
                    heavy_route_one,
                )
                india_route_result = st.session_state.get("india_route_result")
                if (
                    india_route_result is not None
                    and (
                        india_route_result["origin_input"] != india_origin.strip()
                        or india_route_result["destination_input"] != india_destination.strip()
                    )
                ):
                    st.session_state.pop("india_route_result", None)
                    india_route_result = None

                if all_routes_analysis is not None:
                    _render_all_routes_recommendation(
                        india_origin,
                        india_destination,
                        all_routes_analysis,
                    )
                elif india_route_result is not None:
                    _render_india_route(india_route_result)
                else:
                    st.info(
                        "Enter any source and destination in India and select 'Show Map' "
                        "or 'Show All Routes on Map' to view all routes and the recommended route."
                    )

        active_view = st.session_state.get("active_view", "map")
        if active_view == "assistant":
            _render_travel_assistant(chat_id, india_origin, india_destination)
        else:
            if active_view == "traffic":
                _render_traffic_analyser(
                    india_origin,
                    india_destination,
                    auto_run=(auto_trigger_view == "traffic"),
                )
            elif active_view == "search":
                _render_location_search(auto_run=(auto_trigger_view == "search"))
            elif active_view == "smart_ai":
                _render_ai_smart_recommendation(
                    india_origin,
                    india_destination,
                    auto_run=(auto_trigger_view == "smart_ai"),
                )
            elif active_view == "accident":
                _render_accident_risk_prediction(
                    india_origin,
                    india_destination,
                    auto_run=(auto_trigger_view == "accident"),
                )
            elif active_view == "voice":
                _render_voice_assistant(
                    india_origin,
                    india_destination,
                    auto_run=(auto_trigger_view == "voice"),
                    auto_speak=(auto_trigger_view == "voice"),
                )

            _render_travel_assistant(chat_id, india_origin, india_destination)

    with about_column:
        _render_about_routewise()


if __name__ == "__main__":
    main()
