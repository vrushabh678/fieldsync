import math
from .models import CheckIn

def calculate_distance_meters(lat1, lon1, lat2, lon2):
    """Haversine formula to calculate distance in meters between two points."""
    R = 6371000 # Earth radius in meters
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def process_checkin(visit, lat, lng, accuracy_m):
    outlet = visit.outlet
    distance = calculate_distance_meters(lat, lng, outlet.latitude, outlet.longitude)
    
    # NEW: Reject if GPS accuracy is worse than 50 meters
    if accuracy_m and accuracy_m > 50:
        status = 'rejected'
    else:
        status = 'accepted' if distance <= 100 else 'rejected'
        
    return CheckIn.objects.create(
        visit=visit, latitude=lat, longitude=lng,
        accuracy_m=accuracy_m, distance_m=round(distance, 2), status=status
    )
def plan_route(visits, depot_lat=19.9975, depot_lng=73.7898):
    """
    Nearest-Neighbor heuristic: Starts at depot, goes to closest outlet, 
    then closest to that one, etc.
    """
    remaining = list(visits)
    route = []
    current_lat, current_lng = depot_lat, depot_lng
    
    while remaining:
        # Find the closest visit to current position
        closest = min(remaining, key=lambda v: calculate_distance_meters(
            current_lat, current_lng, v.outlet.latitude, v.outlet.longitude
        ))
        route.append(closest)
        remaining.remove(closest)
        current_lat, current_lng = closest.outlet.latitude, closest.outlet.longitude
        
    return route