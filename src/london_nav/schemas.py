import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Search rectangle, not a claim of exact borough or administrative coverage.
TravelMode = Literal["wheelchair", "walking", "transit", "taxi"]

LONDON_BOUNDS = (-0.52, 51.28, 0.34, 51.70)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Place(Model):
    id: str = Field(min_length=1, max_length=250)
    label: str = Field(min_length=1, max_length=300)
    lon: float = Field(ge=-0.52, le=0.34)
    lat: float = Field(ge=51.28, le=51.70)
    source: Literal["ors", "tfl", "map", "example", "current_location"] = "ors"

    @model_validator(mode="after")
    def valid_station_id(self):
        if self.source == 'tfl' and not re.fullmatch(r'tfl:[0-9][A-Za-z0-9-]{1,79}', self.id):
            raise ValueError('Invalid TfL station identifier')
        return self


class WheelchairProfile(Model):
    max_incline_pct: Literal[3, 6, 10, 15] | None = None
    min_width_m: float | None = Field(default=None, ge=0.5, le=3)
    max_kerb_m: Literal[0.03, 0.06, 0.1] | None = None
    avoid_steps: Literal[True] = True


Priority = Literal['balanced', 'fewest_transfers', 'least_walking', 'fastest', 'wheelchair']


class Preferences(Model):
    priority: Priority = 'balanced'
    max_walking_m: float | None = Field(default=None, ge=0, le=50000)
    max_transfers: int | None = Field(default=None, ge=0, le=10)
    avoid_steps: Literal[True] = True


class RouteRequest(Model):
    travel_mode: TravelMode = "wheelchair"
    origin: Place
    destination: Place
    profile: WheelchairProfile = Field(default_factory=WheelchairProfile)
    preferences: Preferences = Field(default_factory=Preferences)

    @model_validator(mode="after")
    def distinct_points(self):
        if (self.origin.lon, self.origin.lat) == (self.destination.lon, self.destination.lat):
            raise ValueError("起点和终点不能相同")
        return self


class LineGeometry(Model):
    type: Literal["LineString"]
    coordinates: list[list[float]] = Field(min_length=2, max_length=100000)

    @model_validator(mode="after")
    def valid_coordinates(self):
        for point in self.coordinates:
            if len(point) not in (2, 3) or not all(math.isfinite(x) for x in point):
                raise ValueError("Invalid coordinate")
            if not (-180 <= point[0] <= 180 and -90 <= point[1] <= 90):
                raise ValueError("Invalid coordinate range")
        return self


class Instruction(Model):
    text: str = Field(max_length=1000)
    distance_m: float = Field(ge=0)


class Route(Model):
    travel_mode: TravelMode = "wheelchair"
    id: str
    geometry: LineGeometry
    distance_m: float = Field(ge=0)
    duration_s: float = Field(ge=0)
    instructions: list[Instruction]
    applied_constraints: dict
    start_offset_m: float = Field(ge=0)
    end_offset_m: float = Field(ge=0)
