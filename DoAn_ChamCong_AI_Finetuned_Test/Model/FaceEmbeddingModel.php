<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/FaceEmbeddingDAO.php';
if (!class_exists('FaceEmbeddingModel', false)) { class_alias(FaceEmbeddingDAO::class, 'FaceEmbeddingModel'); }

