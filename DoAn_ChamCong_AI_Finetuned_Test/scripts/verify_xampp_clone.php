<?php
declare(strict_types=1);
require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/../.env');
require_once __DIR__ . '/../Model/Database.php';
$pdo=Database::getConnection();
$db=(string)$pdo->query('SELECT DATABASE()')->fetchColumn();
if($db!=='doan_chamcong_ai_finetuned_test'){throw new RuntimeException('Wrong active database.');}
$source='doan_chamcong_ai_mariadb';
$tables=$pdo->query("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA='{$source}' AND TABLE_TYPE='BASE TABLE' ORDER BY TABLE_NAME")->fetchAll(PDO::FETCH_COLUMN);
if(count($tables)!==16){throw new RuntimeException('Expected 16 source tables.');}
$mismatch=[];
foreach($tables as $table){$quoted='`'.str_replace('`','``',(string)$table).'`';$src=(int)$pdo->query("SELECT COUNT(*) FROM `{$source}`.{$quoted}")->fetchColumn();$dst=(int)$pdo->query("SELECT COUNT(*) FROM `{$db}`.{$quoted}")->fetchColumn();if($src!==$dst){$mismatch[(string)$table]=[$src,$dst];}}
if($mismatch){throw new RuntimeException('Source and clone row counts differ.');}
$version=(string)$pdo->query('SELECT VERSION()')->fetchColumn();
$counts=[];
foreach(['NhanVien','TaiKhoan','ChamCong','PhanCaNhanVien','CaLamViec','FaceEmbedding','FaceEmbedding_Finetuned'] as $table){$counts[$table]=(int)$pdo->query('SELECT COUNT(*) FROM `'.$table.'`')->fetchColumn();}
$images=(int)$pdo->query('SELECT COUNT(*) FROM FaceEmbedding WHERE AnhKhuonMat IS NOT NULL')->fetchColumn();
$indexes=(int)$pdo->query("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA='{$source}'")->fetchColumn();
$cloneIndexes=(int)$pdo->query("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA='{$db}' AND TABLE_NAME <> 'FaceEmbedding_Finetuned'")->fetchColumn();
$fks=(int)$pdo->query("SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA='{$source}' AND REFERENCED_TABLE_NAME IS NOT NULL")->fetchColumn();
$cloneFks=(int)$pdo->query("SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA='{$db}' AND REFERENCED_TABLE_NAME IS NOT NULL AND TABLE_NAME <> 'FaceEmbedding_Finetuned'")->fetchColumn();
if($indexes!==$cloneIndexes||$fks!==$cloneFks){throw new RuntimeException('Base clone index or foreign-key counts differ.');}
echo json_encode(['status'=>'PASS','server_version'=>$version,'source_database'=>$source,'clone_database'=>$db,'source_base_tables'=>count($tables),'base_table_row_counts_match'=>true,'source_index_count'=>$indexes,'clone_base_index_count'=>$cloneIndexes,'source_foreign_key_count'=>$fks,'clone_base_foreign_key_count'=>$cloneFks,'clone_counts'=>$counts,'legacy_embedding_images'=>$images,'fine_tuned_gallery_is_separate'=>true],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_PRETTY_PRINT),PHP_EOL;