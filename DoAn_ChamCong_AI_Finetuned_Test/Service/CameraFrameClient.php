<?php
declare(strict_types=1);

final class CameraFrameClient
{
    private ?string $lastError = null;
    private ?int $lastHttpStatus = null;

    private function frameUrl(): string
    {
        $url = getenv('CAMERA_FRAME_URL') ?: 'http://127.0.0.1:5100/internal/camera/frame';
        if (!preg_match('/\Ahttp:\/\/127\.0\.0\.1:[0-9]{1,5}\/internal\/camera\/frame\z/D', $url)) {
            throw new RuntimeException('Camera clone URL must target the loopback frame endpoint.');
        }
        return $url;
    }

    public function captureJpeg(): ?string
    {
        $snapshot = $this->captureSnapshot();
        return $snapshot['jpeg'] ?? null;
    }

    public function lastError(): ?string
    {
        return $this->lastError;
    }

    /** Read relay state for a useful, camera-specific error message. */
    public function health(): array
    {
        $url = preg_replace('~/internal/camera/frame$~', '/health', $this->frameUrl());
        if (!is_string($url)) {
            return [];
        }
        $context = stream_context_create(['http' => ['method' => 'GET', 'timeout' => 2.0, 'ignore_errors' => true]]);
        $body = @file_get_contents($url, false, $context);
        if (!is_string($body)) {
            return [];
        }
        $payload = json_decode($body, true);
        return is_array($payload) ? $payload : [];
    }

    /** Fetch a JPEG and its sequence from the single camera owner, retrying briefly on cold-start 503. */
    public function captureSnapshotWithWarmup(int $maxAttempts = 10, int $delayUs = 450000): ?array
    {
        $attempts = max(1, $maxAttempts);
        for ($attempt = 0; $attempt < $attempts; $attempt++) {
            $snapshot = $this->captureSnapshot();
            if ($snapshot !== null) {
                return $snapshot;
            }
            if ($this->lastHttpStatus !== 503 || $attempt >= $attempts - 1) {
                break;
            }
            usleep($delayUs);
        }

        return null;
    }

    /** Fetch a JPEG and its sequence from the single camera owner. */
    public function captureSnapshot(): ?array
    {
        $this->lastHttpStatus = null;
        $context = stream_context_create([
            'http' => [
                'method' => 'GET',
                // Camera initialization can take several seconds on a cold Windows device.
                'timeout' => 20.0,
                'ignore_errors' => true,
            ],
        ]);
        $image = @file_get_contents($this->frameUrl(), false, $context);
        $headers = $http_response_header ?? [];
        if (isset($headers[0]) && preg_match('/^HTTP\/\S+\s+(\d{3})\b/', (string)$headers[0], $statusMatch)) {
            $this->lastHttpStatus = (int)$statusMatch[1];
        }
        $sequence = null;
        foreach ($headers as $header) {
            if (preg_match('/^X-Frame-Sequence:\s*(\d+)\s*$/i', $header, $matches)) {
                $sequence = (int)$matches[1];
                break;
            }
        }

        if (!is_string($image)) {
            $status = $headers[0] ?? 'Camera relay không phản hồi';
            $this->lastError = (string)$status;
            return null;
        }
        if (strlen($image) < 4 || strlen($image) > 2 * 1024 * 1024
            || !str_starts_with($image, "\xFF\xD8") || !str_ends_with($image, "\xFF\xD9")
            || !is_int($sequence) || $sequence < 1) {
            $payload = json_decode($image, true);
            $this->lastError = is_array($payload) && isset($payload['message'])
                ? (string)$payload['message']
                : 'Relay trả về dữ liệu không phải JPEG hợp lệ hoặc thiếu sequence frame.';
            return null;
        }

        $this->lastError = null;
        return ['jpeg' => $image, 'sequence' => $sequence];
    }
}