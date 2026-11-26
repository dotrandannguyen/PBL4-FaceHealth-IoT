<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/FaceEmbeddingModel.php';
require_once __DIR__ . '/../Security/InternalApi.php';
require_once __DIR__ . '/../Security/CsrfToken.php';
require_once __DIR__ . '/AuthController.php';
require_once __DIR__ . '/../Service/AiClient.php';

final class AiController
{
    private FaceEmbeddingModel $embeddings;

    public function __construct()
    {
        $this->embeddings = new FaceEmbeddingModel();
    }

    /** Serve the gallery to the authenticated internal AI1 service, without DB credentials. */
    public function internalFaceGallery(): void
    {
        if (!InternalApi::requireAuthorized()) {
            return;
        }
        if (session_status() === PHP_SESSION_ACTIVE) {
            session_write_close();
        }
        try {
            $this->jsonResponse([
                'success' => true,
                'embeddings' => $this->embeddings->findAllForInternalGallery(),
            ]);
        } catch (Throwable $exception) {
            error_log('Internal face gallery read failed.');
            $this->jsonResponse(['success' => false, 'message' => 'Không thể tải gallery khuôn mặt.'], 503);
        }
    }

    /** Start a read-only recognition session; attendance is written only by the kiosk flow. */
    public function startRecognitionSession(): void
    {
        AuthController::requireAdmin();
        if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
            $this->jsonResponse(['success' => false, 'message' => 'Method Not Allowed.'], 405);
        }
        if (!CsrfToken::isValid()) {
            $this->jsonResponse(['success' => false, 'message' => 'Phiên biểu mẫu hết hạn. Tải lại trang và thử lại.'], 400);
        }
        try {
            $result = (new AiClient())->startRecognitionSession();
            $status = !empty($result['success']) ? 202 : (!empty($result['busy']) ? 409 : 503);
            $this->jsonResponse($result, $status);
        } catch (Throwable $exception) {
            error_log('AI1 recognition session start failed: ' . $exception->getMessage());
            $this->jsonResponse(['success' => false, 'message' => 'AI1 chưa sẵn sàng để nhận diện.'], 503);
        }
    }

    /** Return current recognition session progress to an authenticated Admin. */
    public function recognitionSessionStatus(): void
    {
        AuthController::requireAdmin();
        $sessionId = (string)($_GET['session_id'] ?? '');
        if (!preg_match('/^[a-f0-9]{32}$/D', $sessionId)) {
            $this->jsonResponse(['success' => false, 'message' => 'Mã phiên nhận diện không hợp lệ.'], 400);
        }
        try {
            $result = (new AiClient())->recognitionSessionStatus($sessionId);
            $this->jsonResponse($result, !empty($result['success']) ? 200 : 404);
        } catch (Throwable $exception) {
            error_log('AI1 recognition session status failed: ' . $exception->getMessage());
            $this->jsonResponse(['success' => false, 'message' => 'Không thể đọc trạng thái nhận diện.'], 503);
        }
    }

    private function jsonResponse(array $payload, int $status = 200): void
    {
        http_response_code($status);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: private, no-store');
        echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
        exit;
    }
}
