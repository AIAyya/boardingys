#!/usr/bin/env bash
# Read-only check. Diagnostics go to stderr, the candidate site to stdout.

check_renewal() {
    local lineage renewal hook timer scheduled=no reload=no
    local reload_pattern='systemctl[[:space:]]+reload[[:space:]]+nginx|nginx[[:space:]]+-s[[:space:]]+reload|service[[:space:]]+nginx[[:space:]]+reload'
    if [[ $boardlog_cert == /etc/letsencrypt/live/*/fullchain.pem ]]; then
        lineage=${boardlog_cert%/*}
        renewal=/etc/letsencrypt/renewal/${lineage##*/}.conf
        if [[ -r $renewal ]]; then
            for timer in certbot.timer snap.certbot.renew.timer; do
                if systemctl is-active --quiet "$timer" && systemctl is-enabled --quiet "$timer"; then
                    scheduled=yes
                fi
            done
            if grep -Eq "^[[:space:]]*(installer *= *nginx|(renew|deploy|post)_hook *=.*($reload_pattern))" "$renewal"; then
                reload=yes
            fi
            for hook in /etc/letsencrypt/renewal-hooks/{deploy,post}/*; do
                if [[ -f $hook && -x $hook ]] && grep -Eq "^[^#]*($reload_pattern)" "$hook"; then
                    reload=yes
                fi
            done
        fi
    fi
    printf 'Certbot renewal timer detected: %s. Nginx reload hook detected: %s.\n' "$scheduled" "$reload"
    if [[ $scheduled != yes || $reload != yes ]]; then
        echo 'WARNING: Automatic certificate renewal and Nginx reload are unconfirmed. Verify before expiry.' >&2
        systemctl list-units --type=timer --state=active --no-legend --no-pager |
            awk '$1 ~ /(acme|letsencrypt|certbot|cert-renew)/ {print "Possible renewal timer: " $1}' || true
    fi
}

check_tls() {
    local status served pairs cert key fingerprint
    : "${ip:?Set the public IPv4 address before checking TLS}"
    boardlog_cert=
    boardlog_key=
    nginx -t || return 1
    # Connect locally even when the VM cannot reach its own public address via NAT.
    status=$(curl --silent --show-error --noproxy '*' --max-time 10 --output /dev/null \
        --connect-to "$ip:443:127.0.0.1:443" --write-out '%{http_code}' "https://$ip/") || return 1
    printf 'Existing site on 443: HTTP %s\n' "$status"
    [[ $status == [23]?? ]] || return 1
    served=$(timeout 10 openssl s_client -connect 127.0.0.1:443 -noservername \
        -verify_ip "$ip" -verify_return_error </dev/null 2>/dev/null |
        openssl x509 -noout -fingerprint -sha256) || return 1

    # Only extract literal certificate/key pairs. Never log the full Nginx config.
    pairs=$(nginx -T 2>/dev/null | awk '
        $1 ~ /^(ssl_certificate|ssl_certificate_key)$/ {
            sub(/;$/, "", $2)
            gsub(/^"|"$/, "", $2)
            if ($1 == "ssl_certificate") cert = $2
            else key = $2
            if (cert && key) { print cert, key; cert = key = "" }
        }
        $1 == "}" || $1 == "#" && $2 == "configuration" { cert = key = "" }
    ') || return 1
    while read -r cert key; do
        [[ $cert =~ ^/[a-zA-Z0-9._/-]+$ && $key =~ ^/[a-zA-Z0-9._/-]+$ ]] || continue
        [[ -f $cert && -f $key ]] || continue
        fingerprint=$(openssl x509 -in "$cert" -noout -fingerprint -sha256 2>/dev/null) || continue
        [[ $fingerprint == "$served" ]] || continue
        boardlog_cert=$cert
        boardlog_key=$key
        openssl x509 -in "$cert" -noout -issuer -enddate || return 1
        check_renewal
        return 0
    done <<< "$pairs"
    echo 'Cannot match the certificate served on 443 to a static Nginx certificate/key pair.' >&2
    return 1
}

render_nginx() {
    cat <<NGINX
# Managed by BOARDLOG
server {
    listen 8443 ssl;
    server_name ${ip};
    ssl_certificate ${boardlog_cert:?};
    ssl_certificate_key ${boardlog_key:?};
    ssl_protocols TLSv1.2 TLSv1.3;

    if (\$http_host != "${ip}:8443") { return 421; }
    location / {
        proxy_set_header Host \$http_host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_pass http://127.0.0.1:3100;
    }
}
NGINX
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -Eeuo pipefail
    ip=${1:?Usage: bash deploy/nginx.sh PUBLIC_IPV4}
    python3 -c 'import ipaddress, sys; ipaddress.IPv4Address(sys.argv[1])' "$ip"
    check_tls >&2
    render_nginx
fi
