import random
from datetime import date, timedelta
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from core.models import Outlet, Depot, Visit

User = get_user_model()

class Command(BaseCommand):
    help = 'Seeds the database with fake Nashik-area data'

    def handle(self, *args, **kwargs):
        self.stdout.write("Seeding data...")

        # 1. Create Users
        if not User.objects.filter(username='manager1').exists():
            User.objects.create_user(username='manager1', password='password123', role='manager')
            self.stdout.write("Created manager1")
            
        if not User.objects.filter(username='agent1').exists():
            User.objects.create_user(username='agent1', password='password123', role='field_agent')
            User.objects.create_user(username='agent2', password='password123', role='field_agent')
            self.stdout.write("Created agent1 and agent2")

        # 2. Create Depot (Route start)
        depot, _ = Depot.objects.get_or_create(name="Nashik Central Warehouse", latitude=19.9975, longitude=73.7898)
        self.stdout.write(f"Created Depot: {depot.name}")

        # 3. Create Outlets (using some v1 data)
        outlets_data = [
            ("Sharma General Store", 19.9975, 73.7898),
            ("City Mart", 20.0110, 73.8020),
            ("Sunrise Kirana", 19.9890, 73.7770),
            ("Green Valley Supermart", 20.0110, 73.7749),
            ("Lucky Traders", 19.9950, 73.8100),
            ("Metro Retail", 20.0050, 73.7650),
            ("Om Provision Store", 19.9800, 73.7950),
            ("New Age Grocers", 20.0200, 73.7900),
        ]
        
        created_outlets = []
        for name, lat, lng in outlets_data:
            outlet, _ = Outlet.objects.get_or_create(name=name, defaults={'latitude': lat, 'longitude': lng})
            created_outlets.append(outlet)
        self.stdout.write(f"Created {len(created_outlets)} Outlets")

        # 4. Create Visits for Today
        agent1 = User.objects.get(username='agent1')
        today = date.today()
        
        # Assign 4 outlets to agent1 for today
        for outlet in created_outlets[:4]:
            Visit.objects.get_or_create(agent=agent1, outlet=outlet, planned_date=today, defaults={'status': 'planned'})
        
        self.stdout.write(self.style.SUCCESS("Successfully seeded database with fake data!"))