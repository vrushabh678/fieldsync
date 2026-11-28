import pytest
from django.contrib.auth import get_user_model
from core.services import calculate_distance_meters
from core.models import Outlet, Visit

User = get_user_model()

# Test 1: Math Test (Haversine)
def test_haversine_distance():
    # Nashik to Mumbai is roughly 135 km
    lat1, lon1 = 19.9975, 73.7898 # Nashik
    lat2, lon2 = 19.0760, 72.8777 # Mumbai
    distance = calculate_distance_meters(lat1, lon1, lat2, lon2)
    
    # Check that the distance is between 130km and 145km (converted to meters)
    assert 130000 < distance < 145000

# Test 2: Geofence Logic Test
@pytest.mark.django_db
def test_geofence_rejection():
    user = User.objects.create_user(username='testagent', password='password123', role='field_agent')
    outlet = Outlet.objects.create(name="Test Shop", latitude=19.9975, longitude=73.7898)
    visit = Visit.objects.create(agent=user, outlet=outlet, planned_date='2026-11-28', status='planned')
    
    from core.services import process_checkin
    
    # Check in from 10km away (Rejected)
    checkin_far = process_checkin(visit, 20.0500, 73.7898, accuracy_m=10)
    assert checkin_far.status == 'rejected'
    
    # Check in from exact location (Accepted)
    checkin_close = process_checkin(visit, 19.9975, 73.7898, accuracy_m=10)
    assert checkin_close.status == 'accepted'

# Test 3: Security/Permission Test
@pytest.mark.django_db
def test_agent_cannot_check_in_for_other_agent():
    agent1 = User.objects.create_user(username='agent1', password='pass', role='field_agent')
    agent2 = User.objects.create_user(username='agent2', password='pass', role='field_agent')
    outlet = Outlet.objects.create(name="Shop", latitude=19.99, longitude=73.78)
    
    # Visit belongs to agent2
    visit = Visit.objects.create(agent=agent2, outlet=outlet, planned_date='2026-11-28')
    
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(user=agent1) # Logged in as agent1
    
    # agent1 tries to check in for agent2's visit
    response = client.post(f'/api/visits/{visit.id}/check_in/', {'latitude': 19.99, 'longitude': 73.78})
    
    # It should return 404 Not Found
    assert response.status_code == 404