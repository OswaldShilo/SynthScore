from fastapi import FastAPI, UploadFile, File
import importlib.util
import tempfile
import os
from typing import Optional

from .evaluation import evaluate_answers as fallback_evaluate

app = FastAPI(title="SynthScore Backend")


@app.post("/process-image/")
async def process_image(file: UploadFile = File(...)):
    """Accepts an uploaded image file (bytes) and returns preprocessing metadata.

    This function is intentionally lightweight: it processes the raw bytes into
    an OpenCV image, runs a small denoising/gray conversion pipeline and returns
    a JSON-serializable summary. Replace or extend this to return actual image
    artifacts (saved paths or base64) if needed.
    """
    image_data = await file.read()

    # Save upload to a temp file because the original backend preprocessing
    # utilities expect a file path.
    fd, path = tempfile.mkstemp(suffix=".jpg")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(image_data)

        # Try to load the existing `evaluation_system.py` (preferred) which
        # defines a `preprocess_image(img_path)` function. If that fails, use
        # the local `image_processing.preprocess_image` fallback.
        eval_sys_path = os.path.join(os.path.dirname(__file__), "evaluation_system.py")
        processed: Optional[dict] = None

        if os.path.exists(eval_sys_path):
            try:
                spec = importlib.util.spec_from_file_location("evaluation_system", eval_sys_path)
                eval_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(eval_mod)  # type: ignore

                if hasattr(eval_mod, "preprocess_image"):
                    # call the preprocessing function that expects a file path
                    img, _ = eval_mod.preprocess_image(path)
                    h, w = img.shape[:2]
                    processed = {"width": int(w), "height": int(h), "channels": img.shape[2] if img.ndim == 3 else 1}
            except Exception as e:
                # fall back below
                processed = None

        if processed is None:
            # Try to use a Backend image preprocessing script named either
            # 'image_processing.py' or the original 'Image preprocessing.py'.
            # We attempt dynamic import and call any available
            # `preprocess_image` implementation. If none are available, fall
            # back to a minimal byte-based inlined behavior.
            candidate_files = [
                os.path.join(os.path.dirname(__file__), "image_processing.py"),
                os.path.join(os.path.dirname(__file__), "Image preprocessing.py"),
            ]

            for cand in candidate_files:
                if os.path.exists(cand):
                    try:
                        spec = importlib.util.spec_from_file_location("backend_image_preproc", cand)
                        mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(mod)  # type: ignore
                        if hasattr(mod, "preprocess_image"):
                            func = getattr(mod, "preprocess_image")
                            # Try calling with a file path first (many existing
                            # preprocessors expect a path). If that fails,
                            # try passing raw bytes.
                            try:
                                maybe = func(path)
                                # If function returns an image or metadata,
                                # normalize to a metadata dict.
                                if isinstance(maybe, dict):
                                    processed = maybe
                                else:
                                    # assume it returned an image array
                                    img = maybe[0] if isinstance(maybe, (list, tuple)) else maybe
                                    h, w = img.shape[:2]
                                    processed = {"width": int(w), "height": int(h), "channels": img.shape[2] if img.ndim == 3 else 1}
                                break
                            except Exception:
                                try:
                                    maybe = func(image_data)
                                    if isinstance(maybe, dict):
                                        processed = maybe
                                    else:
                                        img = maybe[0] if isinstance(maybe, (list, tuple)) else maybe
                                        h, w = img.shape[:2]
                                        processed = {"width": int(w), "height": int(h), "channels": img.shape[2] if img.ndim == 3 else 1}
                                    break
                                except Exception:
                                    # try next candidate
                                    processed = None
                    except Exception:
                        processed = None

            if processed is None:
                # As a last resort, provide a tiny byte-based summary
                # (avoid importing a missing module).
                # Lightweight decode using OpenCV if available, otherwise
                # return an error payload.
                try:
                    # Attempt to import cv2 locally to decode
                    import cv2
                    import numpy as np
                    arr = np.frombuffer(image_data, np.uint8)
                    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    if img is not None:
                        h, w = img.shape[:2]
                        processed = {"width": int(w), "height": int(h), "channels": img.shape[2] if img.ndim == 3 else 1}
                    else:
                        processed = {"error": "could not decode image"}
                except Exception:
                    processed = {"error": "no preprocessing available"}

        return {"processed": processed}

    finally:
        try:
            os.remove(path)
        except Exception:
            pass


@app.post("/evaluate/")
async def evaluate(file: UploadFile = File(...)):
    """Accepts a student answer image and returns a lightweight evaluation
    result. The current implementation is a stub — integrate with the
    evaluation pipeline (`evaluation_system.py`) to get real scoring.
    """
    image_data = await file.read()

    # Save the uploaded student image to a temp file. The enhanced evaluator
    # expects file paths for key_pages/student_pages; we'll pass the student
    # temp file and let the evaluator warn if keys are missing.
    fd, student_path = tempfile.mkstemp(suffix=".jpg")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(image_data)

        # Try to use the enhanced evaluator if available. It may depend on
        # external APIs; we import it dynamically and call
        # `auto_grade_student_sheet(key_pages, student_pages)` if present.
        # Prefer an import-safe adapter if present; otherwise try the original
        # enhanced script (may execute example code at import-time and fail).
        enhanced_adapter_path = os.path.join(os.path.dirname(__file__), "enhanced_evaluation_system_adapter.py")
        enhanced_path = os.path.join(os.path.dirname(__file__), "enhanced_evaluation_system.py")

        if os.path.exists(enhanced_adapter_path):
            try:
                spec = importlib.util.spec_from_file_location("enhanced_eval_adapter", enhanced_adapter_path)
                enhanced_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(enhanced_mod)  # type: ignore

                if hasattr(enhanced_mod, "auto_grade_student_sheet"):
                    result = enhanced_mod.auto_grade_student_sheet(key_pages=[], student_pages=[student_path])
                    return {"evaluation": result}
            except Exception:
                pass

        if os.path.exists(enhanced_path):
            try:
                spec = importlib.util.spec_from_file_location("enhanced_eval", enhanced_path)
                enhanced_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(enhanced_mod)  # type: ignore

                if hasattr(enhanced_mod, "auto_grade_student_sheet"):
                    # Call with empty key list and single student page. The
                    # enhanced module will print warnings if keys are missing.
                    result = enhanced_mod.auto_grade_student_sheet(key_pages=[], student_pages=[student_path])
                    return {"evaluation": result}
            except Exception:
                # If the enhanced module fails (for example it executes example
                # code at import time or requires unavailable deps), fall back.
                pass

        # Final fallback: use the lightweight evaluator that saves the file
        # and returns a stub result.
        eval_result = fallback_evaluate(image_data)
        return {"evaluation": eval_result}

    finally:
        try:
            os.remove(student_path)
        except Exception:
            pass
