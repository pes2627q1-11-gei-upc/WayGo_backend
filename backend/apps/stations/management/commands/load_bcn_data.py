from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.stations.models import BikeStation, Charger, ChargerType, ChargingPoint


class Command(BaseCommand):
    help = "Loads 10 Charging Points and 5 Bike Stations for Barcelona"

    def handle(self, *args, **kwargs):
        self.stdout.write("Clearing old data...")
        ChargingPoint.objects.all().delete()
        BikeStation.objects.all().delete()
        ChargerType.objects.all().delete()

        self.stdout.write("Creating Charger Types...")
        ccs2 = ChargerType.objects.create(charger_id="CCS2", name="CCS2 (Combo 2)")
        type2 = ChargerType.objects.create(charger_id="TYPE2", name="Mennekes (Type 2)")
        chademo = ChargerType.objects.create(charger_id="CHADEMO", name="CHAdeMO")

        self.stdout.write("Creating 10 Charging Points in Barcelona...")

        # 1. Sagrada Familia
        cp1 = ChargingPoint.objects.create(
            point_id="CP-BCN-001",
            name="Endolla BCN - Sagrada Familia",
            address="Carrer de Mallorca, 401, Barcelona",
            location=Point(2.1744, 41.4036, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=2,
            status="OPEN",
            speed_category="Fast",
            current_type="DC",
        )
        Charger.objects.create(
            charger_id="CHG-001A",
            charging_point=cp1,
            charger_type=ccs2,
            power=50.0,
            price=0.45,
            schedule="24/7",
        )
        Charger.objects.create(
            charger_id="CHG-001B",
            charging_point=cp1,
            charger_type=type2,
            power=22.0,
            price=0.35,
            schedule="24/7",
        )

        # 2. Sants Estació
        cp2 = ChargingPoint.objects.create(
            point_id="CP-BCN-002",
            name="Electra Sants Estació",
            address="Carrer de Viriat, 39, Barcelona",
            location=Point(2.1399, 41.3794, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=2,
            status="OPEN",
            speed_category="Super-fast",
            current_type="DC",
        )
        Charger.objects.create(
            charger_id="CHG-002A",
            charging_point=cp2,
            charger_type=ccs2,
            power=150.0,
            price=0.55,
            schedule="06:00 - 23:00",
        )
        Charger.objects.create(
            charger_id="CHG-002B",
            charging_point=cp2,
            charger_type=ccs2,
            power=150.0,
            price=0.55,
            schedule="06:00 - 23:00",
        )

        # 3. Plaça Catalunya
        cp3 = ChargingPoint.objects.create(
            point_id="CP-BCN-003",
            name="Iberdrola - Plaça Catalunya",
            address="Plaça de Catalunya, 1, Barcelona",
            location=Point(2.1700, 41.3870, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=1,
            status="OPEN",
            speed_category="Semi-fast",
            current_type="AC",
        )
        Charger.objects.create(
            charger_id="CHG-003A",
            charging_point=cp3,
            charger_type=type2,
            power=22.0,
            price=0.30,
            schedule="24/7",
        )

        # 4. Camp Nou
        cp4 = ChargingPoint.objects.create(
            point_id="CP-BCN-004",
            name="Endolla BCN - Les Corts",
            address="Carrer d'Aristides Maillol, 12, Barcelona",
            location=Point(2.1228, 41.3809, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=2,
            status="CLOSE",
            speed_category="Fast",
            current_type="AC/DC",
        )
        Charger.objects.create(
            charger_id="CHG-004A",
            charging_point=cp4,
            charger_type=ccs2,
            power=50.0,
            price=0.40,
            schedule="08:00 - 22:00",
        )

        # 5. Arc de Triomf
        cp5 = ChargingPoint.objects.create(
            point_id="CP-BCN-005",
            name="Wenea - Arc de Triomf",
            address="Passeig de Lluís Companys, Barcelona",
            location=Point(2.1820, 41.3910, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=1,
            status="OPEN",
            speed_category="Super-fast",
            current_type="DC",
        )
        Charger.objects.create(
            charger_id="CHG-005A",
            charging_point=cp5,
            charger_type=ccs2,
            power=200.0,
            price=0.60,
            schedule="24/7",
        )

        # 6. Glòries
        cp6 = ChargingPoint.objects.create(
            point_id="CP-BCN-006",
            name="Zunder - Glòries",
            address="Plaça de les Glòries Catalanes, Barcelona",
            location=Point(2.1864, 41.4034, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=3,
            status="OPEN",
            speed_category="Fast",
            current_type="AC/DC",
        )
        Charger.objects.create(
            charger_id="CHG-006A",
            charging_point=cp6,
            charger_type=ccs2,
            power=50.0,
            price=0.45,
            schedule="24/7",
        )
        Charger.objects.create(
            charger_id="CHG-006B",
            charging_point=cp6,
            charger_type=chademo,
            power=50.0,
            price=0.45,
            schedule="24/7",
        )
        Charger.objects.create(
            charger_id="CHG-006C",
            charging_point=cp6,
            charger_type=type2,
            power=22.0,
            price=0.30,
            schedule="24/7",
        )

        # 7. Barceloneta
        cp7 = ChargingPoint.objects.create(
            point_id="CP-BCN-007",
            name="Endolla BCN - Passeig Marítim",
            address="Passeig Marítim de la Barceloneta, 15, Barcelona",
            location=Point(2.1895, 41.3784, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=1,
            status="OPEN",
            speed_category="Semi-fast",
            current_type="AC",
        )
        Charger.objects.create(
            charger_id="CHG-007A",
            charging_point=cp7,
            charger_type=type2,
            power=22.0,
            price=0.35,
            schedule="24/7",
        )

        # 8. Gràcia
        cp8 = ChargingPoint.objects.create(
            point_id="CP-BCN-008",
            name="Repsol - Vila de Gràcia",
            address="Travessera de Gràcia, 100, Barcelona",
            location=Point(2.1563, 41.4032, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=2,
            status="OPEN",
            speed_category="Super-fast",
            current_type="DC",
        )
        Charger.objects.create(
            charger_id="CHG-008A",
            charging_point=cp8,
            charger_type=ccs2,
            power=150.0,
            price=0.50,
            schedule="24/7",
        )

        # 9. Poblenou
        cp9 = ChargingPoint.objects.create(
            point_id="CP-BCN-009",
            name="Endolla BCN - 22@",
            address="Carrer de Pujades, 120, Barcelona",
            location=Point(2.2030, 41.3995, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=1,
            status="OPEN",
            speed_category="Fast",
            current_type="DC",
        )
        Charger.objects.create(
            charger_id="CHG-009A",
            charging_point=cp9,
            charger_type=ccs2,
            power=50.0,
            price=0.45,
            schedule="24/7",
        )

        # 10. Montjuïc
        cp10 = ChargingPoint.objects.create(
            point_id="CP-BCN-010",
            name="Endolla BCN - Anella Olímpica",
            address="Passeig Olímpic, 5, Barcelona",
            location=Point(2.1524, 41.3653, srid=4326),
            last_updated=timezone.now(),
            number_of_chargers=1,
            status="CLOSE",
            speed_category="Semi-fast",
            current_type="AC",
        )
        Charger.objects.create(
            charger_id="CHG-010A",
            charging_point=cp10,
            charger_type=type2,
            power=11.0,
            price=0.25,
            schedule="24/7",
        )

        self.stdout.write("Creating 5 Bike Stations (Bicing) in Barcelona...")

        BikeStation.objects.create(
            point_id="BIKE-BCN-001",
            name="Bicing - Parc de la Ciutadella",
            address="Passeig de Picasso, 1, Barcelona",
            location=Point(2.1873, 41.3882, srid=4326),
            available_electric_bikes=6,
            available_mechanical_bikes=10,
            available_slots=4,
            capacity=20,
            system="Bicing",
            operational=True,
            last_updated=timezone.now(),
        )

        BikeStation.objects.create(
            point_id="BIKE-BCN-002",
            name="Bicing - Universitat",
            address="Plaça de la Universitat, Barcelona",
            location=Point(2.1642, 41.3853, srid=4326),
            available_electric_bikes=0,
            available_mechanical_bikes=2,
            available_slots=28,
            capacity=30,
            system="Bicing",
            operational=True,
            last_updated=timezone.now(),
        )

        BikeStation.objects.create(
            point_id="BIKE-BCN-003",
            name="Bicing - Hospital Clínic",
            address="Carrer de Villarroel, 170, Barcelona",
            location=Point(2.1517, 41.3889, srid=4326),
            available_electric_bikes=12,
            available_mechanical_bikes=5,
            available_slots=3,
            capacity=20,
            system="Bicing",
            operational=True,
            last_updated=timezone.now(),
        )

        BikeStation.objects.create(
            point_id="BIKE-BCN-004",
            name="Bicing - Passeig de Gràcia",
            address="Passeig de Gràcia, 43, Barcelona",
            location=Point(2.1652, 41.3925, srid=4326),
            available_electric_bikes=2,
            available_mechanical_bikes=1,
            available_slots=22,
            capacity=25,
            system="Bicing",
            operational=True,
            last_updated=timezone.now(),
        )

        BikeStation.objects.create(
            point_id="BIKE-BCN-005",
            name="Bicing - Fòrum",
            address="Rambla Prim, 2, Barcelona",
            location=Point(2.2199, 41.4116, srid=4326),
            available_electric_bikes=8,
            available_mechanical_bikes=12,
            available_slots=0,
            capacity=20,
            system="Bicing",
            operational=False,
            last_updated=timezone.now(),
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Successfully loaded 10 Charging Points and 5 Bike Stations!"
            )
        )
