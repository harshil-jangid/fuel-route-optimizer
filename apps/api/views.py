from django.db import connection
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthView(APIView):
    throttle_classes = ()

    def get(self, request: Request) -> Response:
        connection.ensure_connection()
        return Response({"status": "ok"})
