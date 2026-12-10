local _, A = ...
local codec = A.codec
local requests, order = {}, {}
A.operations = {translate = "Перевод", explain = "Объяснение", suggest = "Варианты ответа",
                reply = "Ответ", reply_rp = "Ответ RP", draft = "Своя реплика", voice = "Голосовая реплика"}
local replies = {reply = true, reply_rp = true}

local function character()
    local name = UnitName and UnitName("player")
    local realm = GetRealmName and GetRealmName()
    if not codec.readable(name) or not codec.readable(realm) or not codec.hasText(name) or not codec.hasText(realm) then
        return nil
    end
    local key = name .. "-" .. realm
    if #key <= 128 and codec.validUTF8(key) and not key:find("[%z\1-\31\127]") then return key end
end

function A.prepareRequest(op, row, body, reuseCompleted)
    if not A.operations[op] then return nil, "Неизвестная операция." end
    if not row and op ~= "draft" and op ~= "voice" then return nil, "Сначала выберите реплику." end
    local who = character()
    if not who then return nil, "Имя персонажа или мира пока недоступно." end
    body = body or ""
    if not codec.readable(body) or not codec.validUTF8(body) or #body > 2048 or body:find("[%z\1-\31\127]")
        or (op == "draft" and not codec.hasText(body)) or (op ~= "draft" and body ~= "") then
        return nil, "Введите свою реплику одной строкой до 2048 байт."
    end
    local source = row and row.id or ""
    for i = #order, 1, -1 do
        local r = requests[order[i]]
        if (reuseCompleted or not r.result) and r.op == op and r.source == source
            and r.body == body and r.character == who then
            A.lastRequest = r.packet
            return r
        end
    end
    local id = A.nextID()
    local packet = table.concat({"FARP2;Q", id, op, source, codec.hex(who), codec.hex(row and row.channel or ""),
                                codec.hex(row and row.author or ""), codec.hex(row and row.text or ""), codec.hex(body)}, ",")
    if #order == 512 then requests[table.remove(order, 1)] = nil end
    requests[id] = {op = op, source = source, row = row, body = body, character = who, packet = packet}
    order[#order + 1] = id
    A.lastRequest = packet
    return requests[id]
end

function A.request(op, row, body)
    local req, err = A.prepareRequest(op, row, body)
    if not req then return nil, err end
    return req.packet
end

local importLegacy = A.import
function A.import(packet)
    if not codec.readable(packet) or #packet > 49152 then return nil end
    if packet:sub(1, 8) ~= "FARP2;R," then return importLegacy(packet) end
    local fields = {}
    for field in (packet:sub(9) .. ","):gmatch("(.-),") do
        if #fields == 7 then return nil end
        fields[#fields + 1] = field
    end
    local id, op, source = fields[1], fields[2], fields[3]
    local r = requests[id]
    if not r or r.op ~= op or r.source ~= source then
        return nil, nil, "Нет соответствующего запроса в этом сеансе."
    end
    if r.result then
        if r.result == packet then return 0, nil, nil, r end
        return nil, nil, "Для этого запроса уже принят другой результат."
    end
    local count = op == "suggest" and 3 or (replies[op] and 2 or 1)
    if #fields ~= 4 + count then return nil end
    local language = codec.unhex(fields[4], 35)
    if not language or not codec.hasText(language) then return nil end
    local texts, seen = {}, {}
    for i = 1, count do
        local text = codec.unhex(fields[4 + i], 2048)
        if not text or not codec.hasText(text) or (op == "suggest" and seen[text]) then return nil end
        texts[i], seen[text] = text, true
    end
    r.result, r.texts = packet, texts
    if r.row then r.row.result = A.operations[op] .. " · " .. table.concat(texts, " / ") end
    if op == "translate" or op == "explain" or replies[op] then
        A.addHistory({kind = op == "explain" and "E" or "T", id = source, requestID = id,
                      channel = r.row.channel, author = r.row.author, language = language, text = texts[1]})
        if op ~= "explain" then A.acknowledge(source) end
        if not replies[op] then return 1, nil, nil, r end
    end
    local parts = 0
    for i = replies[op] and 2 or 1, #texts do
        local label = (op == "suggest" and ("Вариант " .. i .. " из " .. count) or A.operations[op])
        if r.row then label = label .. " · " .. r.row.author end
        parts = parts + A.addDraft(texts[i], label)
    end
    return 1, math.max(1, #A.drafts - parts + 1), nil, r
end
