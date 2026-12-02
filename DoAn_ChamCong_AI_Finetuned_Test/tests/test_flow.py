"""Manual API flow check. Run explicitly; never send attendance on pytest collection."""

import io
import sys


def main():
    import requests

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    base = 'http://127.0.0.1:5000'

    print('=== Test POST /api/chamcong ===')
    for i in range(3):
        response = requests.post(base + '/api/chamcong', json={'MaNV': 1, 'MaTB': 1}, timeout=5)
        body = response.json()
        print(f'  [{i + 1}] action={body.get("action")} status={body.get("status")}')
        print(f'       msg={body.get("message")}')

    print('\n=== Dashboard Summary ===')
    response = requests.get(base + '/api/dashboard/attendance', timeout=5)
    summary = response.json().get('Summary', {})
    for key, value in summary.items():
        print(f'  {key}: {value}')

    total = summary.get('TongNhanVien', 0)
    attended = summary.get('DaChamCong', 0)
    working = summary.get('DangLamViec', 0)
    unchecked = summary.get('ChuaChamCong', 0)
    print('=== Logic check ===')
    print(f'  DangLamViec({working}) <= DaChamCong({attended}): {working <= attended}')
    print(f'  DaChamCong({attended}) <= TongNhanVien({total}): {attended <= total}')
    print(f'  ChuaChamCong({unchecked}) == {total}-{attended}={total-attended}: {unchecked == total-attended}')


if __name__ == '__main__':
    main()
