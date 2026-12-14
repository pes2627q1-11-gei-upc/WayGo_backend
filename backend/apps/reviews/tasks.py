import json
import logging
import urllib.error
import urllib.request

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import ReviewReport

logger = logging.getLogger(__name__)

MODERATION_PROMPT = """You are a content moderation classifier for WayGo, a sustainable urban mobility app in Barcelona/Catalonia (reviews are in Catalan, Spanish, or English).
Analyze the reported user review below and classify whether it represents an unmistakable, severe policy violation that warrants immediate automatic removal and account suspension.

ONLY choose "AUTO_BLOCK" if the review clearly and unambiguously contains:
1. Severe hate speech, slurs, or dehumanizing attacks based on race, religion, gender, sexual orientation, disability, or nationality.
2. Explicit threats of violence, harassment, or doxxing (sharing phone numbers, home addresses, or private personal data).
3. Obvious commercial spam, phishing links, or scam URLs unrelated to mobility stations.

Choose "SAFE" if the review is legitimate feedback (even if critical or low-rated, e.g., complaining a charger is broken or bikes are missing).
Choose "NEEDS_REVIEW" if the content is borderline, sarcastic, ambiguous, or requires a human moderator's judgment.

Return ONLY a JSON object with keys:
- "verdict": one of "AUTO_BLOCK", "SAFE", "NEEDS_REVIEW"
- "confidence": float between 0.0 and 1.0
- "reasoning": brief 1-2 sentence explanation in Spanish for the human moderator.
"""


def _call_gemini_moderation(payload_text: str) -> dict:
    api_key = getattr(settings, "GEMINI_API_KEY", "")
    if not api_key:
        return {
            "verdict": ReviewReport.AIVerdict.NEEDS_REVIEW,
            "confidence": 0.0,
            "reasoning": "GEMINI_API_KEY no configurada; enviado directamente a revisión humana.",
        }

    model = getattr(settings, "GEMINI_MODERATION_MODEL", "gemini-2.5-flash")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    body = {
        "contents": [
            {
                "parts": [
                    {"text": f"{MODERATION_PROMPT}\n\n{payload_text}"},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(raw_text)
    verdict = parsed.get("verdict", ReviewReport.AIVerdict.NEEDS_REVIEW)
    if verdict not in {
        ReviewReport.AIVerdict.AUTO_BLOCK,
        ReviewReport.AIVerdict.SAFE,
        ReviewReport.AIVerdict.NEEDS_REVIEW,
    }:
        verdict = ReviewReport.AIVerdict.NEEDS_REVIEW

    return {
        "verdict": verdict,
        "confidence": float(parsed.get("confidence", 0.0)),
        "reasoning": str(parsed.get("reasoning", ""))[:1000],
    }


@shared_task(
    bind=True,
    autoretry_for=(urllib.error.URLError, TimeoutError),
    retry_backoff=True,
    max_retries=2,
)
def moderate_review_report(self, report_id: int):
    report = (
        ReviewReport.objects.select_related("review", "review__user")
        .filter(pk=report_id)
        .first()
    )
    if not report or report.status != ReviewReport.Status.PENDING:
        return

    review = report.review
    payload_text = (
        f"Rating: {review.rating}/5\n"
        f"Review comment: {review.comment or '(empty)'}\n"
        f"Report reason: {report.reason}\n"
        f"Reporter description: {report.description or '(none)'}"
    )

    try:
        result = _call_gemini_moderation(payload_text)
    except Exception as exc:
        logger.warning("AI moderation failed for report %s: %s", report_id, exc)
        report.ai_verdict = ReviewReport.AIVerdict.NEEDS_REVIEW
        report.ai_reasoning = "Error temporal al consultar la IA; pendiente de revisión manual."
        report.save(update_fields=["ai_verdict", "ai_reasoning"])
        return

    threshold = getattr(settings, "AI_MODERATION_AUTO_BLOCK_THRESHOLD", 0.90)
    should_auto_block = (
        result["verdict"] == ReviewReport.AIVerdict.AUTO_BLOCK
        and result["confidence"] >= threshold
    )

    with transaction.atomic():
        report = (
            ReviewReport.objects.select_for_update()
            .select_related("review", "review__user")
            .get(pk=report_id)
        )
        if report.status != ReviewReport.Status.PENDING:
            return

        report.ai_verdict = result["verdict"]
        report.ai_confidence = result["confidence"]
        report.ai_reasoning = result["reasoning"]

        if should_auto_block:
            now = timezone.now()
            review = report.review
            author = review.user

            review.is_hidden = True
            review.save(update_fields=["is_hidden"])

            if not author.is_blocked:
                author.is_blocked = True
                author.blocked_at = now
                author.blocked_reason = (
                    f"Bloqueo automático por IA (Denuncia #{report.pk}): "
                    f"{result['reasoning']}"
                )
                author.save(
                    update_fields=["is_blocked", "blocked_at", "blocked_reason"]
                )

            report.status = ReviewReport.Status.RESOLVED
            report.resolved_at = now
            report.admin_notes = (
                "Resuelta automáticamente por la primera capa de moderación IA."
            )
            report.save(
                update_fields=[
                    "ai_verdict",
                    "ai_confidence",
                    "ai_reasoning",
                    "status",
                    "resolved_at",
                    "admin_notes",
                ]
            )
        else:
            report.save(
                update_fields=["ai_verdict", "ai_confidence", "ai_reasoning"]
            )