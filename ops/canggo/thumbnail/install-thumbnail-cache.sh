set -eu
cd "$(dirname "$0")"
site=/opt/1panel/www/sites/chat.canggo.com
assets=$site/thumbnail-cache
http=/opt/1panel/apps/openresty/openresty/conf/http.d/librechat-thumbnails.conf
public=$site/proxy/librechat-thumbnails.conf
container=1Panel-openresty-main
test ! -e "$http"
test ! -e "$public"
install -d -m 755 "$assets/data" "$assets/vendor/resty"
success=0
rollback() {
    if [ "$success" -eq 0 ]; then
        rm -f "$http" "$public"
        docker exec "$container" nginx -t && docker exec "$container" nginx -s reload || true
    fi
}
trap rollback EXIT
install -m 644 thumbnail-cache.lua "$assets/fetch.lua"
base=https://raw.githubusercontent.com/ledgetech/lua-resty-http/v0.17.2/lib/resty
curl -fsSL --retry 2 --max-time 15 "$base/http.lua" -o "$assets/vendor/resty/http.lua"
curl -fsSL --retry 2 --max-time 15 "$base/http_connect.lua" -o "$assets/vendor/resty/http_connect.lua"
curl -fsSL --retry 2 --max-time 15 "$base/http_headers.lua" -o "$assets/vendor/resty/http_headers.lua"
(cd "$assets/vendor/resty" && sha256sum -c <<'SUM'
3587e013ada745c4976280037c5ce4d41a7e463b720bb5e49683ac732caef1cd  http.lua
3b093b4be129f0d3a8ee723dc4b6c1d4d18da466d556ce1b9e3ee314a0b98b7f  http_connect.lua
4dc87bc7c47be6e26e6ab4905945a146649b2b64c8da894d594dec50f6d6dc1a  http_headers.lua
SUM
)
install -m 644 thumbnail-cache-http.conf "$http"
install -m 644 thumbnail-cache-site.conf "$public"
docker exec "$container" nginx -t
docker exec "$container" nginx -s reload
sleep 2
url=https://chat.canggo.com/_search_thumbs/4/lLNaOobeN3BykCf68xJUUwHaMA
for run in 1 2; do
    headers=$(curl --resolve chat.canggo.com:443:127.0.0.1 -fsS --retry 1 --retry-all-errors \
        --max-time 8 -D - -o /dev/null "$url")
    printf '%s\n' "$headers" | grep -Ei '^HTTP/|^(content-type|content-length|x-search-thumbnail-cache):'
    printf '%s\n' "$headers" | grep -iq '^content-type: image/'
done
test "$(curl --resolve chat.canggo.com:443:127.0.0.1 -fsS --max-time 8 -o /dev/null -w '%header{x-search-thumbnail-cache}' "$url")" = HIT
success=1
