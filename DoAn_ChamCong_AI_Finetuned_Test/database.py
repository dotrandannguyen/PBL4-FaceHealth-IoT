"""
database.py — Tầng truy cập dữ liệu (Data Access Layer)
=========================================================
Legacy Flask SQL Server data access is disabled in the XAMPP clone.
KHÔNG chứa business logic — chỉ CRUD thuần.

Schema bổ sung (đã tạo ngoài code):
    CaLamViec(MaCa, TenCa, GioBatDau, GioKetThuc)
    PhanCaNhanVien(MaPhanCa, MaNV, MaCa, NgayLamViec)
    ChamCong.MaCa — FK tới CaLamViec
"""

from datetime import date as _date


# ============================================================
# Kết nối
# ============================================================

def get_connection():
    """Fail closed: the clone's web data path is PHP PDO to XAMPP MySQL."""
    raise RuntimeError(
        "Legacy Flask SQL Server access is disabled in this clone; "
        "use the PHP/XAMPP MySQL application runtime."
    )

def _safe_limit(limit, default=10, max_value=100):
    try:
        value = int(limit)
    except (TypeError, ValueError):
        value = default
    return max(1, min(value, max_value))


# ============================================================
# NhanVien
# ============================================================

def get_all_users():
    """Trả về (MaNV, HoTen) tất cả nhân viên."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT MaNV, HoTen
            FROM NhanVien
            ORDER BY MaNV
        """)
        return cursor.fetchall()
    finally:
        conn.close()


def get_total_employees():
    """Tổng số nhân viên trong hệ thống."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM NhanVien")
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


# ============================================================
# CaLamViec
# ============================================================

def get_all_shifts():
    """
    Tất cả ca làm việc.
    Trả về: (MaCa, TenCa, GioBatDau, GioKetThuc)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT MaCa, TenCa, GioBatDau, GioKetThuc, ISNULL(TrangThai,1)
            FROM CaLamViec
            ORDER BY GioBatDau
        """)
        return cursor.fetchall()
    finally:
        conn.close()


# ============================================================
# PhanCaNhanVien
# ============================================================

def get_employee_shift(ma_nv, ngay_lam_viec):
    """
    Lấy ca làm việc của nhân viên trong ngày chỉ định.

    Trả về row hoặc None nếu chưa phân ca.
    Row: (MaCa, TenCa, GioBatDau, GioKetThuc)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                CLV.MaCa,
                CLV.TenCa,
                CLV.GioBatDau,
                CLV.GioKetThuc

            FROM PhanCaNhanVien PCN

            JOIN CaLamViec CLV
                ON PCN.MaCa = CLV.MaCa

            WHERE
                PCN.MaNV = ?
                AND PCN.NgayLamViec = ?
        """, (ma_nv, ngay_lam_viec))
        return cursor.fetchone()
    finally:
        conn.close()


def assign_shift(ma_nv, ma_ca, ngay_lam_viec):
    """
    Phân ca cho nhân viên trong ngày.
    Mỗi nhân viên chỉ có tối đa 1 ca / ngày.
    Nếu đã có thì UPDATE, chưa có thì INSERT.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()

        # Kiểm tra đã có chưa
        cursor.execute("""
            SELECT MaPhanCa
            FROM PhanCaNhanVien
            WHERE MaNV = ? AND NgayLamViec = ?
        """, (ma_nv, ngay_lam_viec))
        row = cursor.fetchone()

        if row:
            cursor.execute("""
                UPDATE PhanCaNhanVien
                SET MaCa = ?
                WHERE MaNV = ? AND NgayLamViec = ?
            """, (ma_ca, ma_nv, ngay_lam_viec))
        else:
            cursor.execute("""
                INSERT INTO PhanCaNhanVien
                    (MaNV, MaCa, NgayLamViec)
                VALUES (?, ?, ?)
            """, (ma_nv, ma_ca, ngay_lam_viec))

        conn.commit()
    finally:
        conn.close()


# ============================================================
# ChamCong — Check-in / Check-out
# ============================================================

def get_today_record(ma_nv):
    """
    Lấy bản ghi chấm công hôm nay của nhân viên.

    Trả về row hoặc None.
    Row: (MaCC, GioVao, GioRa, MaCa)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT MaCC, GioVao, GioRa, MaCa
            FROM ChamCong
            WHERE
                MaNV = ?
                AND CAST(GioVao AS DATE) = CAST(GETDATE() AS DATE)
        """, (ma_nv,))
        return cursor.fetchone()
    finally:
        conn.close()


def insert_checkin(ma_nv, ma_ca, ma_tb=1, anh_vao=None):
    """
    Tạo bản ghi CHECK-IN.
    GioVao = GETDATE(), GioRa = NULL.
    anh_vao: bytes JPEG hoặc None.
    Trả về MaCC vừa tạo.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO ChamCong
                (MaNV, GioVao, GioRa, MaTB, MaCa, AnhVao)
            OUTPUT INSERTED.MaCC
            VALUES (?, GETDATE(), NULL, ?, ?, ?)
        """, (ma_nv, ma_tb, ma_ca, anh_vao))
        row = cursor.fetchone()
        conn.commit()
        return int(row[0]) if row else None
    finally:
        conn.close()


def update_checkout(ma_cc, anh_ra=None):
    """
    Cập nhật GioRa = GETDATE() và AnhRa cho bản ghi MaCC.
    anh_ra: bytes JPEG hoặc None.
    Trả về số row bị ảnh hưởng.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE ChamCong
            SET
                GioRa = GETDATE(),
                AnhRa = ?
            WHERE MaCC = ?
        """, (anh_ra, ma_cc))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def get_attendance_image(ma_cc, image_type):
    """
    Lấy ảnh bằng chứng chấm công.

    image_type: "in"  → AnhVao
                "out" → AnhRa

    Không cho truyền tên column tùy ý từ client;
    dùng if cố định để tránh SQL injection.

    Trả về bytes hoặc None.
    """
    if image_type == "in":
        column = "AnhVao"
    elif image_type == "out":
        column = "AnhRa"
    else:
        return None  # invalid type

    conn = get_connection()
    try:
        cursor = conn.cursor()
        # column đã được whitelist bởi if ở trên — an toàn
        cursor.execute(f"""
            SELECT {column}
            FROM ChamCong
            WHERE MaCC = ?
        """, (ma_cc,))
        row = cursor.fetchone()
        if row is None:
            return None
        return bytes(row[0]) if row[0] is not None else None
    finally:
        conn.close()


# ============================================================
# ChamCong — Read
# ============================================================

def get_recent_cham_cong(limit=20):
    """
    Lịch sử chấm công gần nhất (dùng cho /api/get_chamcong).
    Trả về: (HoTen, GioVao, GioRa)
    """
    limit = _safe_limit(limit, default=20)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT TOP {limit}
                NV.HoTen,
                CC.GioVao,
                CC.GioRa

            FROM ChamCong CC

            JOIN NhanVien NV
                ON CC.MaNV = NV.MaNV

            ORDER BY CC.GioVao DESC
        """)
        return cursor.fetchall()
    finally:
        conn.close()

def get_employee_attendance_history(ma_nv, limit=30):
    limit = _safe_limit(limit, default=30)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT TOP {limit}
                GioVao, GioRa
            FROM ChamCong
            WHERE MaNV = ?
            ORDER BY GioVao DESC
        """, (ma_nv,))
        return cursor.fetchall()
    finally:
        conn.close()


def get_attendance_by_date(target_date):
    """
    Toàn bộ nhân viên kèm tình trạng chấm công theo ngày được chọn.

    Dùng OUTER APPLY + SELECT TOP 1 để đảm bảo mỗi nhân viên
    CHỈ xuất hiện đúng 1 dòng, kể cả khi ChamCong có nhiều
    bản ghi trong ngày (tránh duplicate nhân viên gây sai KPI).

    Ưu tiên bản ghi có GioVao sớm nhất trong ngày.

    Tham số:
        target_date : date object hoặc string 'YYYY-MM-DD'

    Trả về:
        MaNV, HoTen,
        MaCa, TenCa, GioBatDau, GioKetThuc,
        GioVao, GioRa, MaCC
    """
    if isinstance(target_date, str):
        from datetime import datetime
        target_date = datetime.strptime(target_date, '%Y-%m-%d').date()

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                NV.MaNV,
                NV.HoTen,

                CLV.MaCa,
                CLV.TenCa,
                CLV.GioBatDau,
                CLV.GioKetThuc,

                CC_DAY.GioVao,
                CC_DAY.GioRa,
                CC_DAY.MaCC

            FROM NhanVien NV

            -- Ca làm việc ngày được chọn (parameterized)
            LEFT JOIN PhanCaNhanVien PCN
                ON  NV.MaNV = PCN.MaNV
                AND PCN.NgayLamViec = ?

            LEFT JOIN CaLamViec CLV
                ON PCN.MaCa = CLV.MaCa

            -- Lấy đúng 1 bản ghi ChamCong ngày được chọn (GioVao sớm nhất)
            OUTER APPLY (
                SELECT TOP 1
                    CC.MaCC,
                    CC.GioVao,
                    CC.GioRa
                FROM ChamCong CC
                WHERE
                    CC.MaNV = NV.MaNV
                    AND CAST(CC.GioVao AS DATE) = ?
                ORDER BY CC.GioVao ASC
            ) AS CC_DAY

            ORDER BY NV.MaNV
        """, (target_date, target_date))
        return cursor.fetchall()
    finally:
        conn.close()


def get_today_attendance():
    """Wrapper backward-compatible: chấm công hôm nay."""
    return get_attendance_by_date(_date.today())


def get_today_cham_cong():
    """
    Bản ghi ChamCong hôm nay (đã chấm công).
    Trả về: (HoTen, GioVao, GioRa, MaNV)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                NV.HoTen,
                CC.GioVao,
                CC.GioRa,
                NV.MaNV

            FROM ChamCong CC

            JOIN NhanVien NV
                ON CC.MaNV = NV.MaNV

            WHERE
                CAST(CC.GioVao AS DATE)
                    = CAST(GETDATE() AS DATE)

            ORDER BY CC.GioVao ASC
        """)
        return cursor.fetchall()
    finally:
        conn.close()


def get_weekly_cham_cong():
    """
    Thống kê chấm công 7 ngày gần nhất.
    Trả về: (NgayChamCong, SoNguoiVao, SoNguoiRa)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                CAST(CC.GioVao AS DATE)  AS NgayChamCong,
                COUNT(CC.MaCC)             AS SoNguoiVao,
                SUM(
                    CASE
                        WHEN CC.GioRa IS NOT NULL THEN 1
                        ELSE 0
                    END
                )                        AS SoNguoiRa

            FROM ChamCong CC

            WHERE
                CC.GioVao >= CAST(
                    DATEADD(DAY, -6, GETDATE())
                AS DATE)

            GROUP BY
                CAST(CC.GioVao AS DATE)

            ORDER BY
                NgayChamCong ASC
        """)
        return cursor.fetchall()
    finally:
        conn.close()


# ============================================================
# LichSuSucKhoe
# ============================================================

def insert_health_data(ma_nv, nhip_tim, spo2):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO LichSuSucKhoe (MaNV, NhipTim, SpO2, ThoiGian)
            VALUES (?, ?, ?, GETDATE())
        """, (ma_nv, nhip_tim, spo2))
        conn.commit()
    finally:
        conn.close()


def get_recent_health_data(limit=10):
    """
    Trả về: (HoTen, NhipTim, SpO2, ThoiGian)
    """
    limit = _safe_limit(limit, default=10)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT TOP {limit}
                NV.HoTen,
                SK.NhipTim,
                SK.SpO2,
                SK.ThoiGian

            FROM LichSuSucKhoe SK

            JOIN NhanVien NV
                ON SK.MaNV = NV.MaNV

            ORDER BY SK.ThoiGian DESC
        """)
        return cursor.fetchall()
    finally:
        conn.close()

def get_employee_health_history(ma_nv, limit=30):
    limit = _safe_limit(limit, default=30)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT TOP {limit}
                NhipTim, SpO2, ThoiGian
            FROM LichSuSucKhoe
            WHERE MaNV = ?
            ORDER BY ThoiGian DESC
        """, (ma_nv,))
        return cursor.fetchall()
    finally:
        conn.close()


def get_health_chart_data(limit=20):
    """
    Trả về: (HoTen, NhipTim, ThoiGian) — thứ tự ASC để vẽ chart
    """
    limit = _safe_limit(limit, default=20)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT TOP {limit}
                NV.HoTen,
                SK.NhipTim,
                SK.ThoiGian

            FROM LichSuSucKhoe SK

            JOIN NhanVien NV
                ON SK.MaNV = NV.MaNV

            ORDER BY SK.ThoiGian DESC
        """)
        rows = cursor.fetchall()
        return list(reversed(rows))
    finally:
        conn.close()


# ============================================================
# VaiTro
# ============================================================

def get_all_roles():
    """
    Tất cả vai trò.
    Trả về: (MaVaiTro, TenVaiTro)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT MaVaiTro, TenVaiTro
            FROM VaiTro
            ORDER BY MaVaiTro
        """)
        return cursor.fetchall()
    finally:
        conn.close()


def role_exists(ma_vai_tro):
    """Kiểm tra MaVaiTro có tồn tại trong VaiTro không."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 1 FROM VaiTro WHERE MaVaiTro = ?
        """, (ma_vai_tro,))
        return cursor.fetchone() is not None
    finally:
        conn.close()


# ============================================================
# NhanVien — Quản lý nhân viên
# ============================================================

def get_all_employees(include_inactive=False):
    """
    Tất cả nhân viên kèm tên vai trò.

    Trả về mỗi row:
        (MaNV, HoTen, AnhKhuonMat, MaVaiTro, TenVaiTro)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                NV.MaNV,
                NV.HoTen,
                NV.AnhKhuonMat,
                NV.MaVaiTro,
                VT.TenVaiTro,
                ISNULL(NV.DaXoa,0)

            FROM NhanVien NV

            LEFT JOIN VaiTro VT
                ON NV.MaVaiTro = VT.MaVaiTro

            WHERE (? = 1 OR ISNULL(NV.DaXoa, 0) = 0)
            ORDER BY NV.MaNV
        """, (1 if include_inactive else 0,))
        return cursor.fetchall()
    finally:
        conn.close()


def get_employee_by_id(ma_nv, include_inactive=False):
    """
    Lấy thông tin 1 nhân viên theo MaNV.

    Trả về row hoặc None.
    Row: (MaNV, HoTen, AnhKhuonMat, MaVaiTro, TenVaiTro)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                NV.MaNV,
                NV.HoTen,
                NV.AnhKhuonMat,
                NV.MaVaiTro,
                VT.TenVaiTro,
                ISNULL(NV.DaXoa,0)

            FROM NhanVien NV

            LEFT JOIN VaiTro VT
                ON NV.MaVaiTro = VT.MaVaiTro

            WHERE NV.MaNV = ? AND (? = 1 OR ISNULL(NV.DaXoa, 0) = 0)
        """, (ma_nv, 1 if include_inactive else 0))
        return cursor.fetchone()
    finally:
        conn.close()


def insert_employee(ho_ten, ma_vai_tro):
    """
    Thêm nhân viên mới.
    AnhKhuonMat luôn = NULL khi tạo mới.

    Trả về MaNV vừa tạo (int) hoặc None nếu thất bại.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO NhanVien
                (HoTen, AnhKhuonMat, MaVaiTro)
            OUTPUT INSERTED.MaNV
            VALUES (?, NULL, ?)
        """, (ho_ten, ma_vai_tro))
        row = cursor.fetchone()
        conn.commit()
        return int(row[0]) if row else None
    finally:
        conn.close()


def update_employee(ma_nv, ho_ten, ma_vai_tro):
    """
    Cập nhật thông tin nhân viên.
    CHỈ UPDATE: HoTen, MaVaiTro.
    TUYỆT ĐỐI KHÔNG update AnhKhuonMat.

    Trả về số row bị ảnh hưởng.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE NhanVien
            SET
                HoTen    = ?,
                MaVaiTro = ?
            WHERE MaNV = ?
        """, (ho_ten, ma_vai_tro, ma_nv))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def set_employee_soft_delete(ma_nv, deleted):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE dbo.NhanVien SET DaXoa=? WHERE MaNV=? AND ISNULL(DaXoa,0)<>?", (1 if deleted else 0, ma_nv, 1 if deleted else 0))
        affected = cursor.rowcount
        conn.commit()
        return affected
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_shift_assignments_by_date(work_date):
    conn = get_connection()
    try:
        return conn.cursor().execute("""
            SELECT PCN.MaPhanCa, PCN.MaNV, NV.HoTen, PCN.MaCa, CLV.TenCa,
                   CLV.GioBatDau, CLV.GioKetThuc, PCN.NgayLamViec
            FROM dbo.PhanCaNhanVien PCN
            INNER JOIN dbo.NhanVien NV ON NV.MaNV=PCN.MaNV AND ISNULL(NV.DaXoa,0)=0
            INNER JOIN dbo.CaLamViec CLV ON CLV.MaCa=PCN.MaCa
            WHERE PCN.NgayLamViec=?
            ORDER BY NV.MaNV
        """, (work_date,)).fetchall()
    finally:
        conn.close()


def _assert_employee_shift_allowed(cursor, ma_nv, work_date):
    employee = cursor.execute("SELECT 1 FROM dbo.NhanVien WITH (UPDLOCK,HOLDLOCK) WHERE MaNV=? AND ISNULL(DaXoa,0)=0", (ma_nv,)).fetchone()
    if employee is None:
        raise ValueError("Nhân viên không tồn tại hoặc đã nghỉ việc.")
    attendance = cursor.execute("""
        SELECT TOP (1) 1 FROM dbo.ChamCong WITH (UPDLOCK,HOLDLOCK)
        WHERE MaNV=? AND CONVERT(date, COALESCE(GioVao,GioRa))=?
    """, (ma_nv, work_date)).fetchone()
    if attendance is not None:
        raise ValueError("Không thể thay đổi phân ca vì nhân viên đã có dữ liệu chấm công trong ngày.")


def _require_active_shift(cursor, ma_ca):
    row = cursor.execute("SELECT 1 FROM dbo.CaLamViec WITH (UPDLOCK,HOLDLOCK) WHERE MaCa=? AND ISNULL(TrangThai,1)=1", (ma_ca,)).fetchone()
    if row is None:
        raise ValueError("Ca làm việc không tồn tại hoặc đã ngừng sử dụng.")


def assign_shift_transactional(ma_nv, ma_ca, work_date):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        _assert_employee_shift_allowed(cursor, ma_nv, work_date)
        _require_active_shift(cursor, ma_ca)
        row = cursor.execute("""
            SELECT MaPhanCa, MaCa FROM dbo.PhanCaNhanVien WITH (UPDLOCK,HOLDLOCK)
            WHERE MaNV=? AND NgayLamViec=?
        """, (ma_nv, work_date)).fetchone()
        if row is None:
            cursor.execute("INSERT INTO dbo.PhanCaNhanVien(MaNV,MaCa,NgayLamViec) VALUES(?,?,?)", (ma_nv, ma_ca, work_date))
            result = "created"
        elif int(row[1]) == int(ma_ca):
            result = "unchanged"
        else:
            cursor.execute("UPDATE dbo.PhanCaNhanVien SET MaCa=? WHERE MaPhanCa=?", (ma_ca, row[0]))
            result = "updated"
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _assignments_in_transaction(cursor, employee_ids, shift_id, work_dates):
    _require_active_shift(cursor, shift_id)
    valid = {int(row[0]) for row in cursor.execute(
        "SELECT MaNV FROM dbo.NhanVien WITH (UPDLOCK,HOLDLOCK) WHERE ISNULL(DaXoa,0)=0 AND MaNV IN (" + ",".join("?" for _ in employee_ids) + ")",
        tuple(employee_ids),
    ).fetchall()}
    if valid != set(employee_ids):
        raise ValueError("Danh sách có nhân viên không tồn tại hoặc đã nghỉ việc.")
    result = {"processed": 0, "created": 0, "updated": 0, "skipped": 0}
    for work_date in work_dates:
        for ma_nv in employee_ids:
            result["processed"] += 1
            row = cursor.execute("""
                SELECT MaPhanCa, MaCa FROM dbo.PhanCaNhanVien WITH (UPDLOCK,HOLDLOCK)
                WHERE MaNV=? AND NgayLamViec=?
            """, (ma_nv, work_date)).fetchone()
            if row is not None and int(row[1]) == int(shift_id):
                result["skipped"] += 1
                continue
            _assert_employee_shift_allowed(cursor, ma_nv, work_date)
            if row is None:
                cursor.execute("INSERT INTO dbo.PhanCaNhanVien(MaNV,MaCa,NgayLamViec) VALUES(?,?,?)", (ma_nv, shift_id, work_date))
                result["created"] += 1
            else:
                cursor.execute("UPDATE dbo.PhanCaNhanVien SET MaCa=? WHERE MaPhanCa=?", (shift_id, row[0]))
                result["updated"] += 1
    return result


def bulk_assign_shifts(employee_ids, shift_id, work_dates):
    employee_ids = sorted(set(int(value) for value in employee_ids))
    if not employee_ids or len(employee_ids) > 500 or not work_dates or len(work_dates) > 366:
        raise ValueError("Danh sách nhân viên hoặc ngày phân ca không hợp lệ.")
    conn = get_connection()
    try:
        result = _assignments_in_transaction(conn.cursor(), employee_ids, shift_id, work_dates)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def copy_week_shifts(source_week, target_week):
    from datetime import date, timedelta
    source_start = date.fromisoformat(source_week)
    target_start = date.fromisoformat(target_week)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        rows = cursor.execute("""
            SELECT PCN.MaNV, PCN.MaCa, PCN.NgayLamViec
            FROM dbo.PhanCaNhanVien PCN WITH (UPDLOCK,HOLDLOCK)
            INNER JOIN dbo.NhanVien NV ON NV.MaNV=PCN.MaNV AND ISNULL(NV.DaXoa,0)=0
            WHERE PCN.NgayLamViec BETWEEN ? AND ? ORDER BY PCN.NgayLamViec,PCN.MaNV
        """, (source_start, source_start + timedelta(days=6))).fetchall()
        result = {"processed": 0, "created": 0, "updated": 0, "skipped": 0}
        for ma_nv, ma_ca, work_date in rows:
            target_date = target_start + (work_date - source_start)
            _require_active_shift(cursor, int(ma_ca))
            existing = cursor.execute("""
                SELECT MaPhanCa,MaCa FROM dbo.PhanCaNhanVien WITH (UPDLOCK,HOLDLOCK)
                WHERE MaNV=? AND NgayLamViec=?
            """, (ma_nv, target_date)).fetchone()
            result["processed"] += 1
            if existing is not None and int(existing[1]) == int(ma_ca):
                result["skipped"] += 1
                continue
            _assert_employee_shift_allowed(cursor, int(ma_nv), target_date)
            if existing is None:
                cursor.execute("INSERT INTO dbo.PhanCaNhanVien(MaNV,MaCa,NgayLamViec) VALUES(?,?,?)", (ma_nv, ma_ca, target_date))
                result["created"] += 1
            else:
                cursor.execute("UPDATE dbo.PhanCaNhanVien SET MaCa=? WHERE MaPhanCa=?", (ma_ca, existing[0]))
                result["updated"] += 1
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def unassign_shift_transactional(assignment_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        row = cursor.execute("SELECT MaNV,NgayLamViec FROM dbo.PhanCaNhanVien WITH (UPDLOCK,HOLDLOCK) WHERE MaPhanCa=?", (assignment_id,)).fetchone()
        if row is None:
            conn.rollback()
            return False
        _assert_employee_shift_allowed(cursor, int(row[0]), row[1])
        cursor.execute("DELETE FROM dbo.PhanCaNhanVien WHERE MaPhanCa=?", (assignment_id,))
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_shift(name, start_time, end_time):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        duplicate = cursor.execute("SELECT TOP (1) 1 FROM dbo.CaLamViec WITH (UPDLOCK,HOLDLOCK) WHERE TenCa=? AND GioBatDau=? AND GioKetThuc=?", (name, start_time, end_time)).fetchone()
        if duplicate:
            raise ValueError("Ca làm việc với tên và khung giờ này đã tồn tại.")
        row = cursor.execute("INSERT INTO dbo.CaLamViec(TenCa,GioBatDau,GioKetThuc,TrangThai) OUTPUT INSERTED.MaCa VALUES(?,?,?,1)", (name, start_time, end_time)).fetchone()
        conn.commit()
        return int(row[0])
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_shift(ma_ca, name, start_time, end_time):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        row = cursor.execute("SELECT GioBatDau,GioKetThuc FROM dbo.CaLamViec WITH (UPDLOCK,HOLDLOCK) WHERE MaCa=?", (ma_ca,)).fetchone()
        if row is None:
            return "not_found"
        duplicate = cursor.execute("SELECT TOP (1) 1 FROM dbo.CaLamViec WHERE TenCa=? AND GioBatDau=? AND GioKetThuc=? AND MaCa<>?", (name,start_time,end_time,ma_ca)).fetchone()
        if duplicate:
            return "duplicate"
        changed = str(row[0])[:8] != start_time or str(row[1])[:8] != end_time
        if changed:
            used = cursor.execute("SELECT TOP (1) 1 FROM dbo.ChamCong WITH (UPDLOCK,HOLDLOCK) WHERE MaCa=?", (ma_ca,)).fetchone()
            if used:
                return "time_locked"
        cursor.execute("UPDATE dbo.CaLamViec SET TenCa=?,GioBatDau=?,GioKetThuc=? WHERE MaCa=?", (name,start_time,end_time,ma_ca))
        conn.commit()
        return "updated"
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_shift_status(ma_ca, active):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE dbo.CaLamViec SET TrangThai=? WHERE MaCa=?", (1 if active else 0,ma_ca))
        affected=cursor.rowcount
        conn.commit()
        return affected
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============================================================
# TaiKhoan — Xác thực
# ============================================================

def get_account_by_username(ten_dang_nhap):
    """
    Lấy tài khoản theo TenDangNhap.

    Trả về row hoặc None.
    Row: (MaTK, MaNV, TenDangNhap, MatKhau, HoTen, MaVaiTro, TenVaiTro)
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                TK.MaTK,
                TK.MaNV,
                TK.TenDangNhap,
                TK.MatKhau,
                NV.HoTen,
                NV.MaVaiTro,
                VT.TenVaiTro

            FROM TaiKhoan TK

            JOIN NhanVien NV
                ON TK.MaNV = NV.MaNV

            LEFT JOIN VaiTro VT
                ON NV.MaVaiTro = VT.MaVaiTro

            WHERE TK.TenDangNhap = ?
        """, (ten_dang_nhap,))
        return cursor.fetchone()
    finally:
        conn.close()


def account_exists(ten_dang_nhap):
    """Kiểm tra TenDangNhap đã tồn tại trong TaiKhoan chưa."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 1 FROM TaiKhoan WHERE TenDangNhap = ?
        """, (ten_dang_nhap,))
        return cursor.fetchone() is not None
    finally:
        conn.close()


def insert_account(ma_nv, ten_dang_nhap, mat_khau_hash):
    """
    Tạo tài khoản mới.
    mat_khau_hash phải là mật khẩu ĐÃ HASH (werkzeug).

    Trả về MaTK vừa tạo (int) hoặc None.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO TaiKhoan
                (MaNV, TenDangNhap, MatKhau)
            OUTPUT INSERTED.MaTK
            VALUES (?, ?, ?)
        """, (ma_nv, ten_dang_nhap, mat_khau_hash))
        row = cursor.fetchone()
        conn.commit()
        return int(row[0]) if row else None
    finally:
        conn.close()


def update_account_password(ma_tk, mat_khau_hash):
    """
    Cập nhật mật khẩu cho tài khoản.
    Dùng để migrate mật khẩu từ plaintext sang hash.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE TaiKhoan
            SET MatKhau = ?
            WHERE MaTK = ?
        """, (mat_khau_hash, ma_tk))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


# ============================================================
# FaceEmbedding — Enrollment
# ============================================================

def insert_face_embedding(ma_nv, vector_bytes, so_chieu=512):
    """
    Lưu một face embedding vào FaceEmbedding.

    Tham số:
        ma_nv        : MaNV (int)
        vector_bytes : bytes float32, độ dài = so_chieu * 4
        so_chieu     : số chiều embedding (mặc định 512)

    Trả về MaEmbedding vừa INSERT (int) hoặc None.

    Dùng parameterized query — KHÔNG nối binary vào SQL string.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO FaceEmbedding
                (MaNV, VectorData, SoChieu)
            OUTPUT INSERTED.MaEmbedding
            VALUES (?, ?, ?)
        """, (ma_nv, vector_bytes, so_chieu))
        row = cursor.fetchone()
        conn.commit()
        return int(row[0]) if row else None
    finally:
        conn.close()


def insert_face_embeddings(ma_nv, embeddings, so_chieu=512):
    """Atomically append a group of embeddings; never deletes existing rows."""
    vectors = [bytes(vector) for vector in embeddings]
    if not vectors:
        raise ValueError("At least one embedding is required.")
    expected_bytes = int(so_chieu) * 4
    if any(len(vector) != expected_bytes for vector in vectors):
        raise ValueError(f"Each embedding must contain exactly {expected_bytes} bytes.")

    conn = get_connection()
    try:
        cursor = conn.cursor()
        inserted_ids = []
        for vector in vectors:
            cursor.execute("""
                INSERT INTO FaceEmbedding (MaNV, VectorData, SoChieu)
                OUTPUT INSERTED.MaEmbedding
                VALUES (?, ?, ?)
            """, (ma_nv, vector, so_chieu))
            row = cursor.fetchone()
            if not row:
                raise RuntimeError("FaceEmbedding insert returned no identifier.")
            inserted_ids.append(int(row[0]))
        conn.commit()
        return inserted_ids
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_face_embeddings(ma_nv):
    """
    Lấy tất cả embedding của một nhân viên.

    Trả về list of rows:
        (MaEmbedding, MaNV, VectorData, SoChieu, ThoiGianTao)

    Trả list rỗng nếu không có embedding.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                MaEmbedding,
                MaNV,
                VectorData,
                SoChieu,
                ThoiGianTao
            FROM FaceEmbedding
            WHERE MaNV = ?
            ORDER BY MaEmbedding
        """, (ma_nv,))
        return cursor.fetchall()
    finally:
        conn.close()


def delete_face_embeddings(ma_nv):
    """
    Xóa TẤT CẢ embedding của nhân viên.
    CHỈ gọi khi admin muốn đăng ký lại khuôn mặt.
    KHÔNG tự động gọi trong quá trình capture.

    Trả về số row đã xóa.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM FaceEmbedding
            WHERE MaNV = ?
        """, (ma_nv,))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def count_face_embeddings(ma_nv):
    """
    Đếm số embedding hiện có của nhân viên.
    Dùng để kiểm tra trước khi đăng ký.

    Trả về int.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COUNT(*)
            FROM FaceEmbedding
            WHERE MaNV = ?
        """, (ma_nv,))
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def get_all_face_embeddings():
    """
    Lấy toàn bộ face embedding trong hệ thống, kèm HoTen.

    Dùng cho PHASE 2 — Recognition / Matching.

    Trả về list of rows:
        (MaEmbedding, MaNV, VectorData, SoChieu, HoTen)

    VectorData là bytes (float32 little-endian), KHÔNG encode Base64.
    Trả list rỗng nếu chưa có embedding nào.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                fe.MaEmbedding,
                fe.MaNV,
                fe.VectorData,
                fe.SoChieu,
                nv.HoTen
            FROM FaceEmbedding fe
            JOIN NhanVien nv ON nv.MaNV = fe.MaNV
            ORDER BY fe.MaNV, fe.MaEmbedding
        """)
        return cursor.fetchall()
    finally:
        conn.close()


def count_finetuned_face_embeddings(ma_nv):
    """Count only embeddings created in the fine-tuned model namespace."""
    conn = get_connection()
    try:
        row = conn.cursor().execute(
            "SELECT COUNT(*) FROM dbo.FaceEmbedding_Finetuned WHERE MaNV = ?", (ma_nv,)
        ).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def insert_finetuned_face_embeddings(ma_nv, embeddings, so_chieu=512):
    vectors = [bytes(vector) for vector in embeddings]
    if not vectors or so_chieu != 512 or any(len(vector) != 2048 for vector in vectors):
        raise ValueError("Fine-tuned gallery expects one or more 512D float32 vectors.")
    conn = get_connection()
    try:
        cursor = conn.cursor()
        ids = []
        for vector in vectors:
            row = cursor.execute(
                "INSERT INTO dbo.FaceEmbedding_Finetuned (MaNV,VectorData,SoChieu) OUTPUT INSERTED.MaEmbedding VALUES (?,?,512)",
                (ma_nv, vector),
            ).fetchone()
            if row is None:
                raise RuntimeError("Fine-tuned embedding insert returned no ID.")
            ids.append(int(row[0]))
        conn.commit()
        return ids
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_all_finetuned_face_embeddings():
    """Return the fine-tuned namespace only; Buffalo rows are never mixed."""
    import base64
    import hashlib
    conn = get_connection()
    try:
        rows = conn.cursor().execute("""
            SELECT fe.MaEmbedding, fe.MaNV, fe.VectorData, fe.SoChieu, nv.HoTen
            FROM dbo.FaceEmbedding_Finetuned fe
            INNER JOIN dbo.NhanVien nv ON nv.MaNV=fe.MaNV
            ORDER BY fe.MaNV, fe.MaEmbedding
        """).fetchall()
        result = []
        for row in rows:
            raw = bytes(row[2])
            result.append({
                "ma_embedding": int(row[0]), "ma_nv": int(row[1]), "so_chieu": int(row[3]),
                "ho_ten": str(row[4]), "vector": base64.b64encode(raw).decode("ascii"),
                "sha256": hashlib.sha256(raw).hexdigest(),
            })
        return result
    finally:
        conn.close()


def get_finetuned_enrolled_employee_ids():
    conn = get_connection()
    try:
        rows = conn.cursor().execute(
            "SELECT DISTINCT MaNV FROM dbo.FaceEmbedding_Finetuned ORDER BY MaNV"
        ).fetchall()
        return [int(row[0]) for row in rows]
    finally:
        conn.close()


def get_face_enrolled_employee_ids():
    """Return only IDs in the ArcFace Fine-tuned gallery namespace."""
    return get_finetuned_enrolled_employee_ids()


def get_attendance_history_filtered(tu_ngay=None, den_ngay=None, keyword=None, page=1, limit=20):
    """
    Lấy danh sách lịch sử chấm công với bộ lọc bằng SQL và phân trang.
    Dùng cho trang Lịch sử chấm công của admin.
    """
    conn = get_connection()
    try:
        cursor = conn.cursor()
        
        base_query = """
            FROM ChamCong CC
            JOIN NhanVien NV ON CC.MaNV = NV.MaNV
            LEFT JOIN CaLamViec CLV ON CC.MaCa = CLV.MaCa
            WHERE 1=1
        """
        params = []
        if tu_ngay:
            base_query += " AND CAST(CC.GioVao AS DATE) >= ?"
            params.append(tu_ngay)
        if den_ngay:
            base_query += " AND CAST(CC.GioVao AS DATE) <= ?"
            params.append(den_ngay)
        if keyword:
            keyword = keyword.strip()
            base_query += " AND (NV.HoTen LIKE ? OR CC.MaNV LIKE ?)"
            params.append(f"%{keyword}%")
            params.append(f"%{keyword}%")
            
        # Count total
        cursor.execute(f"SELECT COUNT(CC.MaCC) {base_query}", tuple(params))
        total_row = cursor.fetchone()
        total = total_row[0] if total_row else 0
        
        # Data query
        query = f"""
            SELECT 
                CC.MaCC, CC.MaNV, NV.HoTen, CC.MaCa, CLV.TenCa, 
                CLV.GioBatDau, CLV.GioKetThuc, CC.GioVao, CC.GioRa
            {base_query}
            ORDER BY CC.GioVao DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        offset = (page - 1) * limit
        params.extend([offset, limit])
        
        cursor.execute(query, tuple(params))
        return cursor.fetchall(), total
    finally:
        conn.close()
