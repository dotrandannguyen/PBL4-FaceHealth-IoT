/* Idempotent migration, clone only. This file refuses the source database. */
IF DB_NAME() <> N'DoAn_ChamCong_AI_Finetuned_Test'
    THROW 51000, 'Refusing gallery migration outside DoAn_ChamCong_AI_Finetuned_Test.', 1;
GO
IF OBJECT_ID(N'dbo.FaceEmbedding_Finetuned', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.FaceEmbedding_Finetuned (
        MaEmbedding BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_FaceEmbedding_Finetuned PRIMARY KEY,
        MaNV INT NOT NULL,
        VectorData VARBINARY(MAX) NOT NULL,
        SoChieu INT NOT NULL CONSTRAINT DF_FaceEmbedding_Finetuned_SoChieu DEFAULT (512),
        ThoiGianTao DATETIME2 NOT NULL CONSTRAINT DF_FaceEmbedding_Finetuned_ThoiGianTao DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT CK_FaceEmbedding_Finetuned_Dim CHECK (SoChieu = 512 AND DATALENGTH(VectorData) = 2048),
        CONSTRAINT FK_FaceEmbedding_Finetuned_NhanVien FOREIGN KEY (MaNV) REFERENCES dbo.NhanVien(MaNV)
    );
    CREATE INDEX IX_FaceEmbedding_Finetuned_MaNV ON dbo.FaceEmbedding_Finetuned(MaNV);
END;
GO
SELECT DB_NAME() AS database_name, OBJECT_ID(N'dbo.FaceEmbedding_Finetuned', N'U') AS gallery_table_id;
