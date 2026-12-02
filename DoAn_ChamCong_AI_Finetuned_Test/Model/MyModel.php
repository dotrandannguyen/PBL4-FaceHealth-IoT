<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/MyDAO.php';
if (!class_exists('MyModel', false)) { class_alias(MyDAO::class, 'MyModel'); }

