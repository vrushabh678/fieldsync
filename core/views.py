from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Outlet, Visit
from .serializers import OutletSerializer, VisitSerializer
from .services import process_checkin, plan_route
from drf_spectacular.utils import extend_schema, OpenApiTypes

# --- UI IMPORTS ---
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required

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

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses=OpenApiTypes.OBJECT
    )
    @action(detail=True, methods=['post'])
    def check_in(self, request, pk=None):
        visit = self.get_object()
        lat = request.data.get('latitude')
        lng = request.data.get('longitude')
        accuracy = request.data.get('accuracy_m', 0)

        if not lat or not lng:
            return Response({"error": "latitude and longitude required"}, status=400)

        checkin = process_checkin(visit, float(lat), float(lng), float(accuracy))
        return Response({
            "status": checkin.status,
            "distance_m": checkin.distance_m,
            "message": "Check-in accepted" if checkin.status == 'accepted' else "Too far from outlet"
        })

    @extend_schema(
        responses=VisitSerializer(many=True)
    )
    @action(detail=False, methods=['get'])
    def todays_route(self, request):
        visits = self.get_queryset().filter(status='planned')
        optimized_route = plan_route(visits)
        serializer = self.get_serializer(optimized_route, many=True)
        return Response({
            "total_stops": len(optimized_route),
            "route_order": serializer.data
        })

# ==========================================
# FRONTEND UI VIEWS (Phase 5)
# ==========================================

def login_view(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('dashboard')
    return render(request, 'core/login.html')

def logout_view(request):
    logout(request)
    return redirect('login')

from django.utils import timezone # Add this to your imports at the top

@login_required(login_url='login')
def dashboard(request):
    # localdate() gets TODAY'S date in your local timezone (Asia/Kolkata)
    today = timezone.localdate()
    
    assigned_visits = Visit.objects.filter(agent=request.user, planned_date=today)
    total_assigned = assigned_visits.count()
    completed_count = assigned_visits.filter(status='completed').count()
    
    context = {
        'total_assigned': total_assigned,
        'completed_count': completed_count,
        'visits': assigned_visits
    }
    return render(request, 'core/dashboard.html', context)
# View update

# View update
