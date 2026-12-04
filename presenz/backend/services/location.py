"""LocationService + Classroom geofence helpers."""
import math
from .. import config
from ..common import fail


def distance_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def valid_coords(lat, lng) -> bool:
    return (isinstance(lat, (int, float)) and isinstance(lng, (int, float))
            and -90 <= lat <= 90 and -180 <= lng <= 180)


class LocationService:
    def verify_location(self, classroom: dict, lat, lng, accuracy):
        """Returns the distance in metres. Raises with the doc's failure messages."""
        if not valid_coords(lat, lng):
            fail(400, "LOCATION_REQUIRED", "Location access required")
        if accuracy is not None and accuracy > config.MAX_GPS_ACCURACY_M:
            fail(422, "WEAK_GPS", "Unable to determine location accurately")
        d = distance_m(lat, lng, classroom["lat"], classroom["lng"])
        if d > classroom["radius"]:
            fail(403, "OUTSIDE_GEOFENCE", "You are not within classroom area")
        return round(d, 1)


location_service = LocationService()
