"""Regression contracts for the current Web kiosk attendance interface.

The Tkinter ``gui_attendance.py`` app was removed in commit d796e7a when the
project moved attendance interaction into the PHP Web/Kiosk flow.  These tests
exercise that supported route and its browser client instead of importing a
retired desktop module.
"""
from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
WEB_ROOT = PROJECT_ROOT / 'DoAn_ChamCong_AI'


class KioskWebArchitectureTests(unittest.TestCase):
    def test_web_kiosk_replaces_removed_desktop_attendance_window(self):
        self.assertFalse((PROJECT_ROOT / 'pbl4-face-ai' / 'gui_attendance.py').exists())
        self.assertTrue((WEB_ROOT / 'View' / 'man_hinh_cham_cong.php').is_file())
        self.assertTrue((WEB_ROOT / 'Controller' / 'KioskController.php').is_file())
        self.assertTrue((WEB_ROOT / 'public' / 'js' / 'man_hinh_cham_cong.js').is_file())

    def test_web_route_is_admin_protected_and_connects_kiosk_actions(self):
        index = (WEB_ROOT / 'index.php').read_text(encoding='utf-8')
        controller = (WEB_ROOT / 'Controller' / 'KioskController.php').read_text(encoding='utf-8')

        self.assertIn("$action === 'man-hinh-cham-cong' && $method === 'GET'", index)
        self.assertIn('$kioskController->index();', index)
        self.assertIn("$action === 'kiosk_recognition_start' && $method === 'POST'", index)
        self.assertIn("$action === 'kiosk_record_attendance' && $method === 'POST'", index)
        self.assertIn('AuthController::requireAdmin();', controller)
        self.assertIn('CsrfToken::isValid()', controller)

    def test_browser_uses_fresh_ai_session_then_server_confirmed_attendance(self):
        client = (WEB_ROOT / 'public' / 'js' / 'man_hinh_cham_cong.js').read_text(encoding='utf-8')
        controller = (WEB_ROOT / 'Service' / 'KioskAttendanceService.php').read_text(encoding='utf-8')

        self.assertIn('action=kiosk_recognition_start', client)
        self.assertIn('action=face_recognition_status', client)
        self.assertIn('action=kiosk_record_attendance', client)
        self.assertIn('MATCH is provisional', client)
        self.assertIn("'UNKNOWN'", controller)
        self.assertIn("'RETRY'", controller)
        self.assertIn('recordFromRecognitionSession', controller)

    def test_view_loads_kiosk_client_and_reports_terminal_states(self):
        view = (WEB_ROOT / 'View' / 'man_hinh_cham_cong.php').read_text(encoding='utf-8')
        client = (WEB_ROOT / 'public' / 'js' / 'man_hinh_cham_cong.js').read_text(encoding='utf-8')

        self.assertIn('/public/js/man_hinh_cham_cong.js', view)
        for state in ('UNKNOWN', 'OFFLINE', 'NO_FACE', 'MULTIPLE_FACES', 'STALE_FRAME', 'CẦN QUÉT LẠI'):
            self.assertIn(state, client)


if __name__ == '__main__':
    unittest.main()
