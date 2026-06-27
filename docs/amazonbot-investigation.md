# Investigation: Anomalous Network Traffic on chappie (bazancast.com)

**Status:** Primary issue resolved and verified.

## Quick Reference

- **Host:** chappie - Ubuntu, 192.168.1.128 / Tailscale 100.80.97.107
- **Site:** bazancast.com - WordPress + podcast MP3s
- **Edge:** Cloudflare Free plan + Tunnel (no public ports exposed)
- **Web server:** Apache2 (native)
- **Logs:** /var/log/apache2/wordpress_access.log
- **DocumentRoot:** /var/www/html/wordpress (NOT /var/www/html)

## Root Cause

Amazonbot-Video was bulk-downloading MP3 files: ~31.37GB/day (98% of bandwidth).

## Fixes Applied

1. **robots.txt** - Added Amazonbot block for /podcasts/ (advisory, 30-day cache)
2. **.htaccess** - Immediate UA-based block at /var/www/html/wordpress/podcasts/.htaccess
3. **Rate limiting** - Cloudflare WAF rule on wp-login.php (5 req/min)

## Open Items

1. Cloudflare WAF custom rule to block at edge (before tunnel)
2. Cache rule for robots.txt (shorter TTL)
3. WordPress 2FA for admin login
