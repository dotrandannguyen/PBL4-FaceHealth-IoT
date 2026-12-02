/* Clone-only, repeatable schema extension required by the restored employee/shift CRUD. */
IF DB_NAME() <> N'DoAn_ChamCong_AI_Finetuned_Test'
    THROW 51001, 'Refusing CRUD migration outside DoAn_ChamCong_AI_Finetuned_Test.', 1;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;
IF COL_LENGTH(N'dbo.NhanVien', N'DaXoa') IS NULL
    ALTER TABLE dbo.NhanVien ADD DaXoa BIT NOT NULL CONSTRAINT DF_NhanVien_DaXoa_Clone DEFAULT (0) WITH VALUES;
IF COL_LENGTH(N'dbo.CaLamViec', N'TrangThai') IS NULL
    ALTER TABLE dbo.CaLamViec ADD TrangThai BIT NOT NULL CONSTRAINT DF_CaLamViec_TrangThai_Clone DEFAULT (1) WITH VALUES;
COMMIT TRANSACTION;
GO
SELECT DB_NAME() AS database_name,
       CASE WHEN COL_LENGTH(N'dbo.NhanVien',N'DaXoa') IS NULL THEN 0 ELSE 1 END AS has_employee_soft_delete,
       CASE WHEN COL_LENGTH(N'dbo.CaLamViec',N'TrangThai') IS NULL THEN 0 ELSE 1 END AS has_shift_status;
GO
