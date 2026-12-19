<?php
declare(strict_types=1);

/**
 * Distinguishes genuine direct loopback requests from external traffic
 * forwarded through a local reverse proxy such as Cloudflare Tunnel.
 */
final class LocalRequestGuard
{
    private const PROXY_HEADERS = [
        'HTTP_CF_RAY',
        'HTTP_CF_CONNECTING_IP',
        'HTTP_CF_VISITOR',
        'HTTP_CF_WORKER',
        'HTTP_X_FORWARDED_FOR',
        'HTTP_FORWARDED',
        'HTTP_X_REAL_IP',
    ];

    private const LOOPBACK_ADDRS = [
        '127.0.0.1',
        '::1',
        '::ffff:127.0.0.1',
    ];

    /** True when the request carries Cloudflare or standard reverse-proxy headers. */
    public static function isProxied(?array $server = null): bool
    {
        $source = $server ?? $_SERVER;
        foreach (self::PROXY_HEADERS as $header) {
            if (trim((string)($source[$header] ?? '')) !== '') {
                return true;
            }
        }
        return false;
    }

    /** True when REMOTE_ADDR itself is a local loopback address. */
    public static function isLoopbackAddress(?array $server = null): bool
    {
        $source = $server ?? $_SERVER;
        $remote = trim((string)($source['REMOTE_ADDR'] ?? ''));
        return in_array($remote, self::LOOPBACK_ADDRS, true);
    }

    /** True only for direct loopback requests that did not arrive via a reverse proxy. */
    public static function isDirectLoopback(?array $server = null): bool
    {
        return !self::isProxied($server) && self::isLoopbackAddress($server);
    }

    /**
     * True for direct HTTPS or HTTPS terminated by a local reverse proxy
     * (e.g. cloudflared connecting from loopback).
     */
    public static function isHttps(?array $server = null): bool
    {
        $source = $server ?? $_SERVER;
        $https = trim((string)($source['HTTPS'] ?? ''));
        if ($https !== '' && strtolower($https) !== 'off') {
            return true;
        }
        if (!self::isLoopbackAddress($source)) {
            return false;
        }
        if (strtolower(trim((string)($source['HTTP_X_FORWARDED_PROTO'] ?? ''))) === 'https') {
            return true;
        }
        $cfVisitor = strtolower((string)($source['HTTP_CF_VISITOR'] ?? ''));
        return $cfVisitor !== '' && str_contains($cfVisitor, '"scheme":"https"');
    }
}
