"""Distance, walk-time, and nearest-station tests."""

from pathlib import Path

import pytest

from leaveby.geo import (
    haversine_meters,
    nearest_station,
    walk_minutes_for_distance,
)
from leaveby.gtfs import load_feed
from leaveby.models import Feed

# Downtown Berkeley station coordinates from the vendored fixture.
DBRK_LAT = 37.870110
DBRK_LON = -122.268109
RICH_LAT = 37.936758
RICH_LON = -122.353047


@pytest.fixture
def feed(fixture_dir: Path) -> Feed:
    return load_feed(fixture_dir)


def test_haversine_is_zero_for_the_same_point() -> None:
    assert haversine_meters(DBRK_LAT, DBRK_LON, DBRK_LAT, DBRK_LON) == 0


def test_haversine_dbrk_to_richmond_is_several_kilometers() -> None:
    distance = haversine_meters(DBRK_LAT, DBRK_LON, RICH_LAT, RICH_LON)
    assert 9000 < distance < 12000


def test_walk_minutes_round_up() -> None:
    assert walk_minutes_for_distance(0) == 0
    # 1.4 m/s is 84 meters per minute, so 80 m rounds up to 1 minute.
    assert walk_minutes_for_distance(80) == 1
    assert walk_minutes_for_distance(90) == 2


def test_nearest_station_picks_downtown_berkeley(feed: Feed) -> None:
    station, distance = nearest_station(feed, 37.8715, -122.2681)
    assert station.stop_id == "DBRK"
    assert distance < 200


def test_nearest_station_picks_richmond(feed: Feed) -> None:
    station, distance = nearest_station(feed, RICH_LAT, RICH_LON)
    assert station.stop_id == "RICH"
    assert distance == 0
