"""Standalone REST API endpoints used by article approval notifications."""

import json
import logging

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

logger = logging.getLogger(__name__)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def approved_article(request):
    """Validate and log an authenticated approval callback, then return 202."""
    try:
        payload = json.loads(request.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return Response(
            {'error': 'Request body must contain valid JSON.'},
            status=400,
        )

    required_fields = {'id', 'title', 'content', 'source', 'source_name'}
    if not isinstance(payload, dict) or not required_fields.issubset(payload):
        return Response(
            {
                'error': (
                    'Article id, title, content, source, and source_name '
                    'are required.'
                ),
            },
            status=400,
        )

    logger.info(
        'Approved article received: id=%s title=%r source=%s source_name=%r',
        payload['id'],
        payload['title'],
        payload['source'],
        payload['source_name'],
    )
    return Response(
        {'status': 'received', 'article_id': payload['id']},
        status=202,
    )
