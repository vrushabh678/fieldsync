from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, Outlet, Depot, Visit, CheckIn

# Register the custom User model with the default UserAdmin interface
admin.site.register(User, UserAdmin)

# Register the other models
admin.site.register(Outlet)
admin.site.register(Depot)
admin.site.register(Visit)
admin.site.register(CheckIn)