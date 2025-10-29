"""Lightweight evaluation wrapper used by the FastAPI endpoints.

This module currently provides a small stub for `evaluate_answers`. Replace
the stub with real integration to `evaluation_system.py` (AnswerSheetEvaluator)
when you have an answer key, template and the required dependencies installed.
"""
import tempfile
import os
from typing import Dict, Any


def evaluate_answers(image_bytes: bytes) -> Dict[str, Any]:
    """A placeholder evaluation routine.

    It saves the uploaded bytes to a temporary file and returns a small
    placeholder JSON structure. Hook into your full evaluator to return
    structured marks and feedback.
    """
    # Save the bytes to a temporary file so later code can use a path if needed
    fd, path = tempfile.mkstemp(suffix=".jpg")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(image_bytes)

        # TODO: Replace this block with real evaluation logic that calls the
        # existing evaluation pipeline (for example, load template, extract key,
        # and call AnswerSheetEvaluator.evaluate_student_sheet)
        result = {
            "status": "stub",
            "message": "Saved uploaded image to temp file; evaluation not implemented.",
            "temp_path": path,
        }

        return result

    except Exception as e:
        return {"error": str(e)}

    # Note: Caller should remove the temp file if they do not need it.
