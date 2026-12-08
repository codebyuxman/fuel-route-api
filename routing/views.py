import json

from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

from .services.directions import NoRouteError, RoutingError
from .services.geocoding import GeocodingError
from .services.planner import PlanningError
from .services.trip import cached_trip, plan_trip


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


@method_decorator(csrf_exempt, name="dispatch")
class RoutePlanView(View):
    """GET /api/route/?start=...&finish=...  or  POST JSON {"start": ..., "finish": ...}

    Optional: start_fuel = "full" (default) | "empty" | gallons.
    """

    def get(self, request):
        return self._plan(request, request.GET)

    def post(self, request):
        try:
            payload = json.loads(request.body or b"{}")
        except json.JSONDecodeError:
            return _error("Body must be JSON.", 400)
        if not isinstance(payload, dict):
            return _error("Body must be a JSON object.", 400)
        return self._plan(request, payload)

    def _plan(self, request, params):
        start, finish = params.get("start"), params.get("finish")
        if not start or not finish:
            return _error("Both 'start' and 'finish' are required.", 400)
        try:
            result = plan_trip(str(start), str(finish), params.get("start_fuel"))
        except (PlanningError, NoRouteError) as exc:  # before ValueError: PlanningError subclasses it
            return _error(str(exc), 422)
        except (GeocodingError, ValueError) as exc:
            return _error(str(exc), 400)
        except RoutingError as exc:
            return _error(str(exc), 502)

        map_url = request.build_absolute_uri(reverse("route-map", args=[result["map_key"]]))
        return JsonResponse({**result, "map_url": map_url})


class RouteMapView(View):
    """An HTML map (Leaflet + OpenStreetMap tiles) for a plan the API already computed."""

    def get(self, request, map_key):
        trip = cached_trip(map_key)
        if trip is None:
            raise Http404("Map expired or unknown. Call /api/route/ again.")
        return render(request, "routing/map.html", {"trip": trip, "trip_json": trip})


def index(request):
    return JsonResponse({
        "service": "Fuel route planner",
        "endpoints": {
            "plan": "/api/route/?start=New York, NY&finish=Los Angeles, CA",
            "map": "/map/<map_key>/ (link returned as map_url)",
        },
    })
