from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from routing.models import FuelStation
from routing.services import stations as station_index
from routing.services.directions import Route
from routing.services.geocoding import Place
from routing.services.planner import Candidate, PlanningError, plan_fuel_stops
from routing.services.trip import parse_start_fuel


def c(mile, price, sid=None):
    return Candidate(station_id=sid if sid is not None else int(mile), mile=float(mile), price=float(price), offset_miles=0.0)


class PlannerTests(SimpleTestCase):
    def plan(self, stations, total, start_fuel=500, tol=0.0):
        return plan_fuel_stops(stations, total, max_range_miles=500, miles_per_gallon=10,
                               start_fuel_miles=start_fuel, price_tolerance=tol)

    def test_short_trip_needs_no_stop(self):
        plan = self.plan([c(100, 3.0)], total=450)
        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost, 0)

    def test_buys_only_what_is_needed_to_reach_destination(self):
        # Full tank (500 mi), trip 700 mi, one station at mile 300.
        plan = self.plan([c(300, 3.0)], total=700)
        self.assertEqual(len(plan.stops), 1)
        # Arrive with 200 mi left, need 400 more -> 200 mi = 20 gal.
        self.assertAlmostEqual(plan.stops[0].gallons, 20.0)
        self.assertAlmostEqual(plan.total_cost, 60.0)

    def test_prefers_cheaper_station_in_range(self):
        # Expensive at 100, cheap at 450: skip the expensive one entirely.
        plan = self.plan([c(100, 5.0), c(450, 2.0)], total=900)
        self.assertEqual([s.candidate.mile for s in plan.stops], [450.0])
        self.assertAlmostEqual(plan.stops[0].gallons, 40.0)  # 450 - 50 left in tank

    def test_fills_up_when_cheapest_and_next_is_pricier(self):
        # Cheap at 400; next stations are expensive -> fill the tank at 400.
        plan = self.plan([c(400, 2.0), c(800, 4.0), c(1100, 4.0)], total=1200)
        first = plan.stops[0]
        self.assertEqual(first.candidate.mile, 400.0)
        self.assertAlmostEqual(first.gallons, 40.0)  # from 100 mi left to a full 500
        self.assertAlmostEqual(plan.total_gallons, (1200 - 500) / 10)

    def test_total_gallons_equals_distance_minus_start_fuel(self):
        stations = [c(i * 150, 3.0 + (i % 3) * 0.1) for i in range(1, 19)]
        plan = self.plan(stations, total=2800, start_fuel=500)
        self.assertAlmostEqual(plan.total_gallons, (2800 - 500) / 10, places=6)

    def test_gap_longer_than_range_raises(self):
        with self.assertRaises(PlanningError):
            self.plan([c(400, 3.0), c(1000, 3.0)], total=1400)

    def test_no_station_reachable_from_start_raises(self):
        with self.assertRaises(PlanningError):
            self.plan([c(50, 3.0)], total=600, start_fuel=10)

    def test_greedy_matches_brute_force_on_small_cases(self):
        import itertools

        # Brute force over integer-gallon purchases at 3 stations on a 900-mile trip.
        stations = [c(200, 3.4), c(380, 2.9), c(760, 3.1)]
        total, cap = 900, 50
        best = None
        for buys in itertools.product(range(0, cap + 1, 1), repeat=len(stations)):
            fuel, pos, cost, ok = 50.0, 0.0, 0.0, True
            for st, g in zip(stations, buys):
                fuel -= (st.mile - pos) / 10
                if fuel < -1e-9 or fuel + g > cap + 1e-9:
                    ok = False
                    break
                fuel += g
                cost += g * st.price
                pos = st.mile
            if ok and fuel - (total - pos) / 10 >= -1e-9:
                best = cost if best is None else min(best, cost)
        plan = self.plan(stations, total)
        self.assertAlmostEqual(plan.total_cost, best, places=6)

    def test_tolerance_reduces_tiny_stops(self):
        stations = [c(100 * i, 3.0 - 0.01 * i) for i in range(1, 28)]
        exact = self.plan(stations, total=2800, tol=0.0)
        tolerant = self.plan(stations, total=2800, tol=0.05)
        self.assertLess(len(tolerant.stops), len(exact.stops))
        self.assertLessEqual(tolerant.total_cost - exact.total_cost, 0.05 * 50 * len(tolerant.stops))


class StartFuelTests(SimpleTestCase):
    def test_parse(self):
        self.assertEqual(parse_start_fuel(None, 500, 10), 500)
        self.assertEqual(parse_start_fuel("empty", 500, 10), 0)
        self.assertEqual(parse_start_fuel("20", 500, 10), 200)
        self.assertEqual(parse_start_fuel("99", 500, 10), 500)
        with self.assertRaises(ValueError):
            parse_start_fuel("lots", 500, 10)


# A straight east-west road along latitude 40 from lon -100 to about -84.3 (~830 miles).
ROAD = [[-100 + i * 0.1, 40.0] for i in range(158)]


class RouteApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        rows = [
            ("CHEAP STOP", -95.0, "2.50"),    # ~265 mi in
            ("PRICEY STOP", -96.0, "4.50"),   # ~212 mi in
            ("FAR STOP", -88.0, "3.00"),      # ~635 mi in
            ("OFF ROUTE", -94.0, "1.00", 41.0),  # 69 mi north of the road -> ignored
        ]
        for i, r in enumerate(rows):
            FuelStation.objects.create(
                opis_id=i + 1, name=r[0], address="I-80", city="Town", state="NE", rack_id=1,
                price=Decimal(r[2]), latitude=r[3] if len(r) > 3 else 40.0, longitude=r[1], geocode_source="test",
            )

    def setUp(self):
        cache.clear()
        station_index.reset()
        route = Route(coordinates=ROAD, distance_miles=830.0, duration_hours=12.0)
        places = {"A": Place("A", "A", 40.0, -100.0), "B": Place("B", "B", 40.0, -84.3)}
        self.route_patch = mock.patch("routing.services.trip.fetch_route", return_value=route)
        self.geo_patch = mock.patch("routing.services.trip.geocode", side_effect=lambda q: places[q])
        self.fetch_route = self.route_patch.start()
        self.geo_patch.start()
        self.addCleanup(mock.patch.stopall)

    def test_plan_endpoint(self):
        resp = self.client.get("/api/route/", {"start": "A", "finish": "B"})
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        names = [s["name"] for s in data["fuel_stops"]]
        self.assertNotIn("OFF ROUTE", names)
        self.assertNotIn("PRICEY STOP", names)
        self.assertEqual(names[0], "CHEAP STOP")
        self.assertAlmostEqual(data["summary"]["gallons_purchased"], (830 - 500) / 10, places=1)
        self.assertEqual(data["route"]["geometry"]["type"], "LineString")
        self.assertEqual(data["routing_api_calls"], 1)
        self.assertIn("/map/", data["map_url"])

    def test_one_routing_call_and_cached_map(self):
        first = self.client.get("/api/route/", {"start": "A", "finish": "B"}).json()
        self.client.post("/api/route/", {"start": "A", "finish": "B"}, content_type="application/json")
        self.assertEqual(self.fetch_route.call_count, 1)
        page = self.client.get(first["map_url"])
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "CHEAP STOP")

    def test_missing_params(self):
        self.assertEqual(self.client.get("/api/route/", {"start": "A"}).status_code, 400)

    def test_unknown_map(self):
        self.assertEqual(self.client.get("/map/nope/").status_code, 404)
