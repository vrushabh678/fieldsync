from django.contrib import admin
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from core.views import OutletViewSet, VisitViewSet, login_view, logout_view, dashboard, ui_check_in
from core.views import OutletViewSet, VisitViewSet, login_view, logout_view, dashboard, ui_check_in, spoof_lab

# Create a router for our API endpoints
router = DefaultRouter()
router.register(r'outlets', OutletViewSet)
router.register(r'visits', VisitViewSet)

urlpatterns = [
    path('admin/', admin.site.urls),
    
    # Frontend UI Routes (Phase 5)
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('', dashboard, name='dashboard'),  # Root URL goes to dashboard
    path('spoof-lab/', spoof_lab, name='spoof_lab'),
    path('check-in/<int:visit_id>/', ui_check_in, name='ui_check_in'), # <-- NEW ROUTE
    
    # API Endpoints
    path('api/', include(router.urls)),
    
    # Auth
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    
    # Docs
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]