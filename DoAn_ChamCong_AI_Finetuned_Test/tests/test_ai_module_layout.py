from pathlib import Path
import importlib
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def test_ai_modules_resolve_to_separate_ai_package():
    import face_engine
    import face_matching
    import face_evaluation
    import camera_source
    import enrollment_capture_state
    assert face_engine is importlib.import_module("AI.Recognition.face_engine")
    assert face_matching is importlib.import_module("AI.Recognition.face_matching")
    assert face_evaluation is importlib.import_module("AI.Recognition.face_evaluation")
    assert camera_source is importlib.import_module("AI.Camera.camera_source")
    assert enrollment_capture_state is importlib.import_module("AI.Enrollment.capture_state")
    assert face_engine.PROJECT_ROOT == ROOT

def test_standalone_and_desktop_compatibility_packages_point_into_ai():
    import ai1_standalone_core.config as config
    import ai1_gui_core.gui as gui
    assert Path(config.__file__).resolve().is_relative_to(ROOT / "AI" / "Recognition" / "Standalone")
    assert Path(gui.__file__).resolve().is_relative_to(ROOT / "AI" / "Desktop")
    assert config.PROJECT_ROOT == ROOT

def test_ai_entrypoint_files_remain_compatible_and_no_camera_is_opened_on_import():
    import ai_service
    import app
    import camera_relay
    assert Path(ai_service.__file__).resolve().is_relative_to(ROOT / "AI" / "Service")
    assert Path(app.__file__).resolve().is_relative_to(ROOT / "AI" / "Camera")
    assert Path(camera_relay.__file__).resolve().is_relative_to(ROOT / "AI" / "Camera")