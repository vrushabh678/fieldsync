from django.contrib import messages
from django.db import IntegrityError
import json
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, OpenApiTypes

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .models import Outlet, Visit
from .serializers import OutletSerializer, VisitSerializer
from .services import process_checkin, plan_route

User = get_user_model()

# ==========================================
# API VIEWS
# ==========================================

class OutletViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Outlet.objects.filter(active=True)
    serializer_class = OutletSerializer
    permission_classes = [IsAuthenticated]

class VisitViewSet(viewsets.ModelViewSet):
    queryset = Visit.objects.all()
    serializer_class = VisitSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.role == 'manager':
            return Visit.objects.all()
        return Visit.objects.filter(agent=user)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=['post'])
    def check_in(self, request, pk=None):
        visit = self.get_object()
        lat = request.data.get('latitude')
        lng = request.data.get('longitude')
        accuracy = request.data.get('accuracy_m', 0)

        if not lat or not lng:
            return Response({"error": "latitude and longitude required"}, status=400)

        checkin = process_checkin(visit, float(lat), float(lng), float(accuracy))
        
        if checkin.status == 'accepted':
            visit.status = 'completed'
            visit.save()

        return Response({
            "status": checkin.status,
            "distance_m": checkin.distance_m,
            "message": "Check-in accepted" if checkin.status == 'accepted' else "Too far from outlet"
        })

    @extend_schema(responses=VisitSerializer(many=True))
    @action(detail=False, methods=['get'])
    def todays_route(self, request):
        visits = self.get_queryset().filter(status='planned')
        optimized_route = plan_route(visits)
        serializer = self.get_serializer(optimized_route, many=True)
        return Response({"total_stops": len(optimized_route), "route_order": serializer.data})

# ==========================================
# FRONTEND UI VIEWS
# ==========================================

from django.contrib import messages # Add this to your imports at the top

def login_view(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            messages.success(request, f"Signed in as {user.username} ({user.get_role_display()}).")
            if user.role == 'manager':
                return redirect('manager_dashboard')
            next_url = request.GET.get('next', 'dashboard')
            return redirect(next_url)
        else:
            messages.error(request, "Invalid username or password. Please try again.")
    return render(request, 'core/login.html')

def logout_view(request):
    logout(request)
    return redirect('login')

# --- AGENT DASHBOARD ---
@login_required(login_url='login')
def dashboard(request):
    # If a manager accidentally lands here, send them to their dashboard
    if request.user.role == 'manager':
        return redirect('manager_dashboard')
        
    today = timezone.localdate()
    assigned_visits = Visit.objects.filter(agent=request.user, planned_date=today)
    total_assigned = assigned_visits.count()
    completed_count = assigned_visits.filter(status='completed').count()
    
    map_data = []
    for visit in assigned_visits:
        map_data.append({'name': visit.outlet.name, 'lat': visit.outlet.latitude, 'lng': visit.outlet.longitude})

    context = {
        'total_assigned': total_assigned,
        'completed_count': completed_count,
        'visits': assigned_visits,
        'map_data': map_data
    }
    return render(request, 'core/dashboard.html', context)

@login_required(login_url='login')
def manager_dashboard(request):
    if request.user.role != 'manager':
        return redirect('dashboard')

    agents = User.objects.filter(role='field_agent')
    outlets = Outlet.objects.filter(active=True)
    visits = Visit.objects.all().order_by('-planned_date')

    if request.method == 'POST':
        form_type = request.POST.get('form_type')

        # --- FORM 1: CREATE AGENT ---
        if form_type == 'create_agent':
            username = request.POST.get('username')
            password = request.POST.get('password')
            
            # Check if the username already exists
            if User.objects.filter(username=username).exists():
                messages.error(request, f"Agent '{username}' already exists. Please choose a different username.")
            else:
                User.objects.create_user(username=username, password=password, role='field_agent')
                messages.success(request, f"Agent '{username}' created successfully!")
                return redirect('manager_dashboard')

        # --- FORM 2: ASSIGN VISIT ---
        elif form_type == 'assign_visit':
            agent_id = request.POST.get('agent')
            outlet_id = request.POST.get('outlet')
            planned_date = request.POST.get('planned_date')

            if agent_id and outlet_id and planned_date:
                try:
                    # Try to create the visit
                    Visit.objects.create(
                        agent_id=agent_id,
                        outlet_id=outlet_id,
                        planned_date=planned_date,
                        status='planned'
                    )
                    
                    # Get names for the success message
                    agent_name = User.objects.get(id=agent_id).username
                    outlet_name = Outlet.objects.get(id=outlet_id).name
                    messages.success(request, f"Visit successfully assigned to {agent_name} at {outlet_name} on {planned_date}.")
                    return redirect('manager_dashboard')
                    
                except IntegrityError:
                    # This triggers if the exact same visit is assigned twice
                    messages.error(request, "This visit is already assigned to this agent on this date.")

    context = {
        'agents': agents,
        'outlets': outlets,
        'visits': visits,
    }
    return render(request, 'core/manager_dashboard.html', context)

@login_required(login_url='login')
@require_POST
@login_required(login_url='login')
@require_POST
def ui_check_in(request, visit_id):
    try:
        visit = Visit.objects.get(id=visit_id, agent=request.user)
    except Visit.DoesNotExist:
        return JsonResponse(
            {"status": "rejected", "message": "Visit not found or unauthorized."},
            status=404,
        )

    # Parse body — support BOTH JSON (dashboard) and form-encoded (Swagger/curl)
    if (request.content_type or "").startswith("application/json"):
        try:
            data = json.loads(request.body or b"{}")
        except ValueError:
            return JsonResponse(
                {"status": "rejected", "message": "Invalid JSON body."},
                status=400,
            )
    else:
        data = request.POST

    lat = data.get("latitude")
    lng = data.get("longitude")
    accuracy = data.get("accuracy", 0)

    if not lat or not lng:
        return JsonResponse(
            {"status": "rejected", "message": "Missing coordinates."},
            status=400,
        )

    checkin = process_checkin(visit, float(lat), float(lng), float(accuracy))

    if checkin.status == "accepted":
        visit.status = "completed"
        visit.save()
        return JsonResponse(
            {
                "status": "accepted",
                "message": f"Success! {checkin.distance_m}m from outlet.",
            }
        )
    else:
        return JsonResponse(
            {
                "status": "rejected",
                "message": f"Rejected! Too far ({checkin.distance_m}m).",
            }
        )

@login_required(login_url='login')
def spoof_lab(request):
    visits = (
        Visit.objects
        .select_related('agent', 'outlet')
        .order_by('-id')[:50]
    )
    return render(request, 'core/spoof_v2.html', {'visits': visits})