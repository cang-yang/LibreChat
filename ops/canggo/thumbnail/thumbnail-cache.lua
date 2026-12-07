local root = "/www/sites/chat.canggo.com/thumbnail-cache"
if not package.loaded["resty.http"] then
    local old_path = package.path
    package.path = root .. "/vendor/?.lua;" .. old_path
    local ok, err = pcall(require, "resty.http")
    package.path = old_path
    if not ok then
        error(err)
    end
end

local host_number, id = ngx.var.uri:match("^/_search_thumbs/([1-4])/([A-Za-z0-9_-]+)$")
if not host_number or #id > 80 or #id < 12 or ngx.req.get_method() ~= "GET" then
    return ngx.exit(404)
end

local max_bytes = 512 * 1024
local deadline = ngx.now() + 5
local http = require("resty.http").new()
http:set_timeouts(1200, 1000, 2500)
local host = "ts" .. host_number .. ".mm.bing.net"
local ok = http:connect({ scheme = "https", host = host, port = 443, ssl_verify = true })
if not ok then
    return ngx.exit(502)
end

local function fail()
    http:close()
    return ngx.exit(502)
end

local response = http:request({
    method = "GET",
    path = "/th?id=OIP." .. id .. "&pid=15.1",
    headers = { Host = host, Accept = "image/jpeg,image/png,image/webp" },
})
if not response or response.status ~= 200 then
    return fail()
end

local mime = response.headers["Content-Type"]
local size = tonumber(response.headers["Content-Length"])
if (mime ~= "image/jpeg" and mime ~= "image/png" and mime ~= "image/webp")
    or (size and size > max_bytes) then
    return fail()
end

local chunks, total = {}, 0
while true do
    local ms_left = math.floor((deadline - ngx.now()) * 1000)
    if ms_left < 1 then
        return fail()
    end
    http:set_timeout(math.min(ms_left, 2000))
    local chunk, err = response.body_reader(16384)
    if err then
        return fail()
    end
    if not chunk then
        break
    end
    total = total + #chunk
    if total > max_bytes then
        return fail()
    end
    chunks[#chunks + 1] = chunk
end

local body = table.concat(chunks)
local valid = (mime == "image/jpeg" and body:sub(1, 3) == "\255\216\255")
    or (mime == "image/png" and body:sub(1, 8) == "\137PNG\r\n\26\n")
    or (mime == "image/webp" and body:sub(1, 4) == "RIFF" and body:sub(9, 12) == "WEBP")
if not valid then
    return fail()
end
http:set_keepalive()
ngx.header["Content-Type"] = mime
ngx.header["Content-Length"] = #body
ngx.print(body)
