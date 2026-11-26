<?php
declare(strict_types=1);

/** Internal client for the dedicated AI1 service; camera ownership stays in PBL4's AI service. */
final class AiClient
{
    private string $baseUrl;

    public function __construct(?string $baseUrl = null)
    {
        $this->baseUrl = rtrim($baseUrl ?? (
            getenv('AI1_SERVICE_URL') ?: (getenv('AI_SERVICE_URL') ?: 'http://127.0.0.1:5002')
        ), '/');
    }

    public function health(): array
    {
        return $this->requestJson('GET', '/health');
    }

    public function refreshGallery(): array
    {
        return $this->requestJson('POST', '/api/ai/gallery/refresh');
    }

    public function inspectEnrollmentImage(string $jpeg, string $expectedPose): array
    {
        return $this->requestEnrollmentJson('/api/ai/enrollment/inspect', $jpeg, $expectedPose);
    }

    public function captureEnrollmentSample(string $jpeg, string $expectedPose, ?string $referenceVector = null): array
    {
        return $this->requestEnrollmentJson('/api/ai/enrollment/capture', $jpeg, $expectedPose, $referenceVector);
    }

    public function recognizeJpeg(string $jpeg): array
    {
        return $this->send('POST', '/api/ai/recognize-image', $jpeg, 20, 'image/jpeg', true);
    }

    public function startRecognitionSession(): array
    {
        return $this->requestJson('POST', '/api/ai/recognition-sessions');
    }

    public function recognitionSessionStatus(string $sessionId): array
    {
        return $this->requestJson('GET', $this->sessionPath('recognition-sessions', $sessionId));
    }

    public function startEnrollmentSession(): array
    {
        return $this->requestJson('POST', '/api/ai/enrollment-sessions');
    }

    public function startManualEnrollmentLock(): array
    {
        return $this->requestJson('POST', '/api/ai/enrollment-manual-lock');
    }

    public function enrollmentSessionStatus(string $sessionId): array
    {
        return $this->requestJson('GET', $this->sessionPath('enrollment-sessions', $sessionId));
    }

    public function enrollmentSessionSamples(string $sessionId): array
    {
        return $this->requestJson('GET', $this->sessionPath('enrollment-sessions', $sessionId) . '/samples');
    }

    public function cancelEnrollmentSession(string $sessionId): array
    {
        return $this->requestJson('POST', $this->sessionPath('enrollment-sessions', $sessionId) . '/cancel');
    }

    public function closeEnrollmentSession(string $sessionId): array
    {
        return $this->requestJson('POST', $this->sessionPath('enrollment-sessions', $sessionId) . '/close');
    }

    private function sessionPath(string $kind, string $sessionId): string
    {
        if (!in_array($kind, ['recognition-sessions', 'enrollment-sessions'], true)
            || !preg_match('/^[a-f0-9]{32}$/D', $sessionId)) {
            throw new InvalidArgumentException('AI session ID is invalid.');
        }

        return '/api/ai/' . $kind . '/' . $sessionId;
    }

    private function requestJson(string $method, string $path): array
    {
        return $this->send($method, $path, $method === 'POST' ? '{}' : '', $method === 'POST' ? 30 : 4);
    }

    private function requestEnrollmentJson(
        string $path,
        string $jpeg,
        string $expectedPose,
        ?string $referenceVector = null
    ): array {
        $payload = ['image' => base64_encode($jpeg), 'expected_pose' => $expectedPose];
        if ($referenceVector !== null) {
            $payload['reference_vector'] = base64_encode($referenceVector);
        }
        return $this->send('POST', $path, json_encode($payload, JSON_THROW_ON_ERROR), 20);
    }

    private function send(
        string $method,
        string $path,
        string $content,
        int $timeout,
        string $contentType = 'application/json',
        bool $allowConflict = false
    ): array {
        $token = getenv('PBL4_INTERNAL_TOKEN') ?: '';
        if ($token === '') {
            throw new RuntimeException('AI1 internal token is not configured.');
        }
        $headers = "Accept: application/json\r\nContent-Type: {$contentType}\r\nAuthorization: Bearer {$token}\r\n";
        $context = stream_context_create(['http' => [
            'method' => $method,
            'header' => $headers,
            'content' => $content,
            'timeout' => $timeout,
            'ignore_errors' => true,
            'follow_location' => 0,
        ]]);
        $body = @file_get_contents($this->baseUrl . $path, false, $context, 0, 8 * 1024 * 1024 + 1);
        if (!is_string($body) || strlen($body) > 8 * 1024 * 1024) {
            throw new RuntimeException('AI1 service is unavailable.');
        }
        $status = 0;
        foreach ($http_response_header ?? [] as $header) {
            if (preg_match('/^HTTP\/\S+\s+(\d{3})\b/', $header, $matches)) {
                $status = (int)$matches[1];
            }
        }
        $response = json_decode($body, true);
        $accepted = ($status >= 200 && $status < 300)
            || ($status === 409 && is_array($response) && ($response['success'] ?? null) === false);
        if (!is_array($response) || !is_bool($response['success'] ?? null) || !$accepted) {
            throw new RuntimeException('AI1 service returned an invalid response.');
        }
        return $response;
    }
}
