from django.contrib import admin
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from core.views import OutletViewSet, VisitViewSet, login_view, logout_view, dashboard, ui_check_in

router = DefaultRouter()
router.register(r'outlets', OutletViewSet)
router.register(r'visits', VisitViewSet)

urlpatterns = [
    path('admin/', admin.site.urls),
    
    # Frontend UI Routes
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('', dashboard, name='dashboard'),
    path('check-in/<int:visit_id>/', ui_check_in, name='ui_check_in'), # <-- THE MISSING ROUTE
    
    # API Endpoints
    path('api/', include(router.urls)),
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]
