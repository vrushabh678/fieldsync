from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, Outlet, Depot, Visit, CheckIn

# Create a custom admin class to show our custom 'role' field
class CustomUserAdmin(UserAdmin):
    # Add the 'role' field to the default admin form
    fieldsets = UserAdmin.fieldsets + (
        (None, {'fields': ('role',)}),
    )
    # Add a column for Role in the user list view
    list_display = ['username', 'email', 'role', 'is_staff']

# Register the custom user admin
admin.site.register(User, CustomUserAdmin)

admin.site.register(Outlet)
admin.site.register(Depot)
admin.site.register(Visit)
admin.site.register(CheckIn)