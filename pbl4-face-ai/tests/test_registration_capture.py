"""Regression contracts for the supported Web face-enrollment flow.

The old Tkinter ``gui_register.py`` was removed in commit d796e7a alongside
the move to PHP enrollment pages and the browser client.  The lower-level
capture helpers remain unit-tested, while the UI assertions now cover the
current Web/controller/AI1 integration instead of importing the retired GUI.
"""
import io
import re
from pathlib import Path
import sys
import unittest
import types
from unittest.mock import patch

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WEB_ROOT = PROJECT_ROOT / 'DoAn_ChamCong_AI'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.registration_capture import assess_frame, capture_sample, render_guide, guide_bounds


def sample_face(pose='frontal', bbox=(220, 105, 420, 385)):
    nose = {'frontal': (320, 224), 'left': (310, 224), 'right': (330, 224),
            'up': (320, 195), 'down': (320, 240)}[pose]
    return types.SimpleNamespace(
        bbox=np.array(bbox), kps=np.array([(280, 180), (360, 180), nose, (290, 260), (350, 260)]),
        det_score=.99, embedding=np.ones(512, dtype=np.float32))


def php_method_body(source, method):
    match = re.search(r'(?:public|private|protected) function ' + re.escape(method) + r'\([^)]*\)[^{]*\{', source)
    if match is None:
        raise AssertionError(f'PHP method {method} is missing')
    tail = source[match.end():]
    next_method = re.search(r'^\s*(?:public|private|protected) function ', tail, re.MULTILINE)
    return tail[:next_method.start()] if next_method else tail


class CaptureGateTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.random.default_rng(123).integers(65, 195, (480, 640, 3), dtype=np.uint8)

    def test_all_five_valid_poses_pass_but_wrong_pose_is_red(self):
        for pose in ('frontal', 'left', 'right', 'up', 'down'):
            self.assertTrue(assess_frame(self.frame, [sample_face(pose)], pose).ready, pose)
        self.assertFalse(assess_frame(self.frame, [sample_face()], 'left').ready)

    def test_capture_requires_one_centered_face_at_the_right_distance(self):
        cases = [([], 'No face'), ([sample_face(), sample_face()], 'One person'),
                 ([sample_face(bbox=(290, 200, 350, 290))], 'Move closer'),
                 ([sample_face(bbox=(160, 40, 480, 470))], 'Move back'),
                 ([sample_face(bbox=(20, 105, 220, 385))], 'Center')]
        for faces, reason in cases:
            result = assess_frame(self.frame, faces, 'frontal')
            self.assertFalse(result.ready)
            self.assertIn(reason, result.short_message)

    def test_blur_darkness_bad_confidence_and_bad_landmarks_block_capture(self):
        face = sample_face()
        self.assertFalse(assess_frame(np.zeros_like(self.frame), [face]).ready)
        self.assertFalse(assess_frame(np.full_like(self.frame, 128), [face]).ready)
        face.det_score = float('nan')
        self.assertFalse(assess_frame(self.frame, [face]).ready)
        face.det_score = .99
        face.kps = None
        self.assertFalse(assess_frame(self.frame, [face]).ready)

    def test_capture_keeps_paired_sample_shape_and_full_frame_image(self):
        with patch('src.enrollment_samples.sample_from_frame') as encode:
            with self.assertRaises(ValueError):
                capture_sample(self.frame, [sample_face(bbox=(0, 0, 10, 10))], 'frontal')
            encode.assert_not_called()
        sample, crop = capture_sample(self.frame, [sample_face()], 'frontal')
        self.assertEqual(set(sample), {'pose', 'image', 'vector'})
        self.assertEqual(sample['vector'].shape, (512,))
        self.assertAlmostEqual(float(np.linalg.norm(sample['vector'])), 1., places=5)
        self.assertEqual(crop.shape, (280, 200, 3))
        with Image.open(io.BytesIO(sample['image'])) as original:
            self.assertEqual(original.size, (640, 480))

    def test_guide_rendering_does_not_mutate_input(self):
        original = self.frame.copy()
        x1, _y1, x2, _y2 = guide_bounds(self.frame.shape)
        self.assertAlmostEqual((x1 + x2) / 2, 320, delta=1)
        rendered = render_guide(self.frame, [sample_face()], assess_frame(self.frame, [sample_face()]))
        self.assertEqual(rendered.shape, self.frame.shape)
        np.testing.assert_array_equal(self.frame, original)
        self.assertFalse(np.array_equal(rendered, original))


class WebEnrollmentArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = (WEB_ROOT / 'index.php').read_text(encoding='utf-8')
        cls.controller = (WEB_ROOT / 'Controller' / 'FaceEnrollmentController.php').read_text(encoding='utf-8')
        cls.client = (WEB_ROOT / 'public' / 'js' / 'face_registration_page.js').read_text(encoding='utf-8')
        cls.view = (WEB_ROOT / 'View' / 'face_registration.php').read_text(encoding='utf-8')
        cls.embedding_model = (WEB_ROOT / 'Model' / 'FaceEmbeddingModel.php').read_text(encoding='utf-8')

    def test_web_enrollment_replaces_retired_tkinter_registration_window(self):
        self.assertFalse((PROJECT_ROOT / 'pbl4-face-ai' / 'gui_register.py').exists())
        self.assertTrue((WEB_ROOT / 'View' / 'face_registration.php').is_file())
        self.assertTrue((WEB_ROOT / 'Controller' / 'FaceEnrollmentController.php').is_file())
        self.assertTrue((WEB_ROOT / 'public' / 'js' / 'face_enrollment.js').is_file())
        self.assertIn('/public/js/face_registration_page.js', self.view)

    def test_browser_keeps_five_pose_order_auto_manual_and_capture_routes(self):
        pose_block = re.search(r'const poses = \[(.*?)\n\s*\];', self.client, re.DOTALL)
        self.assertIsNotNone(pose_block)
        pose_keys = re.findall(r"key:\s*'([^']+)'", pose_block.group(1))
        self.assertEqual(pose_keys, ['frontal', 'left', 'right', 'up', 'down'])
        for action in ('face_enrollment_start', 'face_enrollment_pose', 'face_enrollment_capture',
                       'face_enrollment_complete', 'face_enrollment_cancel'):
            self.assertIn(f"post('{action}'", self.client)
            self.assertIn(action, self.index)
        self.assertIn('const HOLD_DURATION_MS = 250', self.client)
        self.assertIn('if (payload.pose_ok)', self.client)
        self.assertIn('await captureCurrentPose()', self.client)
        self.assertIn("e.code === 'Space'", self.client)

    def test_mutating_controller_methods_require_admin_session_and_csrf(self):
        for method in ('start', 'inspectPose', 'capture', 'complete', 'cancel', 'deleteRegistration'):
            body = php_method_body(self.controller, method)
            self.assertIn('$this->requestEmployeeId()', body, method)
            self.assertIn('$this->requirePostCsrf()', body, method)

        set_source = php_method_body(self.controller, 'setCameraSource')
        self.assertIn('AuthController::requireAdmin()', set_source)
        self.assertIn('$this->requirePostCsrf()', set_source)
        self.assertIn('AuthController::requireAdmin();', php_method_body(self.controller, 'requestEmployeeId'))

    def test_enrollment_stages_five_samples_before_persisting(self):
        complete = php_method_body(self.controller, 'complete')
        self.assertIn('count(self::POSES)', complete)
        self.assertIn('replaceByEmployee(', complete)
        self.assertIn('checkDuplicateInsideTransaction(', self.embedding_model)
        self.assertIn('$pdo->commit()', self.embedding_model)


if __name__ == '__main__':
    unittest.main()
