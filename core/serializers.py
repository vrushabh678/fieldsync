from rest_framework import serializers
from .models import User, Outlet, Depot, Visit, CheckIn

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'role']

class OutletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Outlet
        fields = '__all__'

class DepotSerializer(serializers.ModelSerializer):
    class Meta:
        model = Depot
        fields = '__all__'

class VisitSerializer(serializers.ModelSerializer):
    outlet_name = serializers.ReadOnlyField(source='outlet.name')
    agent_name = serializers.ReadOnlyField(source='agent.username')
    
    class Meta:
        model = Visit
        fields = ['id', 'agent', 'agent_name', 'outlet', 'outlet_name', 'planned_date', 'status']

class CheckInSerializer(serializers.ModelSerializer):
    class Meta:
        model = CheckIn
        fields = '__all__'