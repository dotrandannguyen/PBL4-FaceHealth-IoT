-- Apply only to the verified PBL4 clone after backing up and checking restore.
ALTER TABLE phienchamcong
  ADD COLUMN BoSungVao JSON NULL,
  ADD COLUMN BoSungRa JSON NULL;
