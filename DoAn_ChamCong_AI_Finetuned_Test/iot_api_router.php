<?php
declare(strict_types=1);

$path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/';
$allowed = [
    '/api/iot/start' => 'POST',
    '/api/iot/biometrics' => 'POST',
    '/api/iot/abort' => 'POST',
];
if (!isset($allowed[$path])) {
    http_response_code(404);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(['ok' => false, 'code' => 'IOT_ROUTE_NOT_FOUND']);
    return true;
}
if (($_SERVER['REQUEST_METHOD'] ?? 'GET') !== $allowed[$path]) {
    http_response_code(405);
    header('Allow: ' . $allowed[$path]);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(['ok' => false, 'code' => 'METHOD_NOT_ALLOWED']);
    return true;
}
if (!empty($_SERVER['HTTP_CF_RAY']) || !empty($_SERVER['HTTP_CF_CONNECTING_IP'])
    || !empty($_SERVER['HTTP_CF_VISITOR']) || !empty($_SERVER['HTTP_CF_WORKER'])) {
    http_response_code(403);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(['ok' => false, 'code' => 'DEVICE_API_LOCAL_ONLY']);
    return true;
}
$remote = trim((string)($_SERVER['REMOTE_ADDR'] ?? ''));
$packed = @inet_pton($remote);
$local = false;
if (is_string($packed) && strlen($packed) === 4) {
    $octets = array_values(unpack('C4', $packed));
    [$a, $b] = $octets;
    $local = $a === 10 || ($a === 172 && $b >= 16 && $b <= 31)
        || ($a === 192 && $b === 168) || $a === 127 || ($a === 169 && $b === 254);
} elseif (is_string($packed) && strlen($packed) === 16) {
    $local = $packed === str_repeat("\0", 15) . "\x01"
        || ((ord($packed[0]) & 0xfe) === 0xfc)
        || (ord($packed[0]) === 0xfe && (ord($packed[1]) & 0xc0) === 0x80);
}
if (!$local) {
    http_response_code(403);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(['ok' => false, 'code' => 'DEVICE_API_LOCAL_ONLY']);
    return true;
}
// Keep the application router's base path at the project root for this API-only listener.
$_SERVER['SCRIPT_NAME'] = '/index.php';
$_SERVER['PHP_SELF'] = '/index.php';
$_SERVER['SCRIPT_FILENAME'] = __DIR__ . '/index.php';
require __DIR__ . '/index.php';
return true;
