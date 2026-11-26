<?php
declare(strict_types=1);

/** Reads frames from the existing PBL4 camera owner; this class never opens a camera. */
final class CameraFrameClient
{
    private string $frameUrl;

    public function __construct(?string $frameUrl = null)
    {
        $this->frameUrl = $frameUrl ?? (
            getenv('CAMERA_FRAME_URL') ?: ((getenv('AI_SERVICE_URL') ?: 'http://127.0.0.1:5001') . '/internal/camera/frame')
        );
    }

    public function captureJpeg(?string $source = null): ?string
    {
        return $this->captureSnapshot($source)['jpeg'] ?? null;
    }

    /** One HTTP request asks the existing service to read one fresh camera frame. */
    public function captureSnapshot(?string $source = null): ?array
    {
        $url = $this->frameUrl;
        if ($source !== null && in_array($source, ['local', 'esp32'], true)) {
            $url .= (strpos($url, '?') === false ? '?' : '&') . 'source=' . urlencode($source);
        }
        $token = getenv('PBL4_INTERNAL_TOKEN') ?: '';
        if ($token === '') {
            return null;
        }
        $context = stream_context_create(['http' => [
            'method' => 'GET',
            'header' => "Authorization: Bearer {$token}\r\nCache-Control: no-cache\r\n",
            'timeout' => 2.0,
            'ignore_errors' => true,
            'follow_location' => 0,
        ]]);
        $image = @file_get_contents($url, false, $context, 0, 5 * 1024 * 1024 + 1);
        $status = 0;
        $sequence = null;
        foreach ($http_response_header ?? [] as $header) {
            if (preg_match('/^HTTP\/\S+\s+(\d{3})\b/', $header, $matches)) {
                $status = (int)$matches[1];
            } elseif (preg_match('/^X-Frame-Sequence:\s*(\d+)\s*$/i', $header, $matches)) {
                $sequence = (int)$matches[1];
            }
        }
        if ($status !== 200 || !is_string($image) || strlen($image) < 4 || strlen($image) > 5 * 1024 * 1024
            || !str_starts_with($image, "\xFF\xD8") || !str_ends_with($image, "\xFF\xD9")) {
            return null;
        }
        $size = @getimagesizefromstring($image);
        if ($size === false || $size[2] !== IMAGETYPE_JPEG || $size[0] * $size[1] > 16000000) {
            return null;
        }

        // Current group camera service reads the singleton camera for every
        // request but omits sequence metadata. A unique request sequence keeps
        // enrollment's duplicate-request guard active without claiming camera
        // timestamps that the upstream service does not provide.
        static $requestSequence = 0;
        $requestSequence = max($requestSequence + 1, (int)(hrtime(true) / 1000));
        return ['jpeg' => $image, 'sequence' => $sequence ?? $requestSequence];
    }
}
