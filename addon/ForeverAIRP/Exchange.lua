local _, A = ...
local L = A.L
local codec = A.codec
local requests, order = {}, {}
A.operations = {translate = L("Translation"), translate_reply = L("Reply translation"), explain = L("Explanation"), suggest = L("Reply options"),
                reply = L("Reply"), reply_rp = L("RP reply"), draft = L("My message"), draft_rp = L("My RP message"), voice = L("Voice message")}
local replies = {reply = true, reply_rp = true}

local function hasName(value)
    return codec.readable(value) and codec.hasText(value)
end

function A.characterName()
    local getName = UnitNameUnmodified or UnitName or UnitFullName
    local name, surname
    if getName then name, surname = getName("player") end

    local regional = RegionalUniqueNamesEnabled and RegionalUniqueNamesEnabled()
    local realm = not regional and GetRealmName and GetRealmName()
    local key
    if hasName(realm) then
        if not hasName(name) then return nil end
        key = name .. "-" .. realm
    else
        -- Forever names are unique within a region. The second name component is the surname.
        if issecretvalue and (issecretvalue(name) or issecretvalue(surname)) then return nil end
        if hasName(name) and hasName(surname) then
            key = name .. " " .. surname
        else
            local fullName = GetUnitName and GetUnitName("player")
            key = hasName(fullName) and fullName or name
            if not hasName(key) then return nil end
        end
        local region = GetCurrentRegionName and GetCurrentRegionName()
        if hasName(region) then key = key .. " (" .. region .. ")" end
    end
    if #key <= 128 and codec.validUTF8(key) and not key:find("[%z\1-\31\127]") then return key end
end

function A.prepareRequest(op, row, body, reuseCompleted, session)
    if not A.operations[op] then return nil, L("Unknown operation.") end
    local draft = op == "draft" or op == "draft_rp"
    if not row and not draft and op ~= "voice" then return nil, L("Choose a message first.") end
    local who = A.characterName()
    if not who then return nil, L("Character name unavailable. Try again after the world loads.") end
    body = body or ""
    local needsBody = draft or op == "translate_reply"
    if not codec.readable(body) or not codec.validUTF8(body) or #body > 2048 or body:find("[%z\1-\31\127]")
        or (needsBody and not codec.hasText(body)) or (not needsBody and body ~= "") then
        return nil, L("Enter your message on one line, up to 2048 bytes.")
    end
    local source = row and row.id or ""
    local fields = table.concat({op, source, codec.hex(who), codec.hex(row and row.channel or ""),
                                 codec.hex(row and row.author or ""), codec.hex(row and row.text or ""), codec.hex(body)}, ",")
    local suffix, historyCount, historyTotal = "", 0, 0
    if session then
        -- Reserve the maximum wire ID length so retrying the same snapshot keeps the same boundary.
        suffix, historyCount, historyTotal = A.sessionSuffix(session, row, 49152 - #"FARP2;Q," - 80 - 1 - #fields)
    end
    local tail = "," .. fields .. suffix
    -- Standalone drafts have no source ID. Identical text can start a different message in the same tab.
    local composition = not row and session and draft and session.composition or nil
    for i = #order, 1, -1 do
        local r = requests[order[i]]
        if (reuseCompleted or not r.result) and r.op == op and r.source == source
            and (not composition or r.panelEntry == composition)
            and r.body == body and r.character == who and r.packet == "FARP2;Q," .. order[i] .. tail then
            A.lastRequest = r.packet
            return r
        end
    end
    local id = A.nextID()
    local packet = "FARP2;Q," .. id .. tail
    if #order == 512 then
        local oldest = table.remove(order, 1)
        local expired = requests[oldest]
        if expired.fromPanel then A.expireTranslation(expired) end
        requests[oldest] = nil
    end
    requests[id] = {op = op, source = source, row = row, body = body, character = who, packet = packet,
                    panelEntry = composition, historyCount = historyCount, historyTotal = historyTotal,
                    sessionID = session and session.id, shareHistory = session and session.share}
    order[#order + 1] = id
    A.lastRequest = packet
    return requests[id]
end

function A.discardSessionRequests(sessionID)
    for i = #order, 1, -1 do
        local id = order[i]
        local req = requests[id]
        if req.sessionID == sessionID then
            if A.lastRequest == req.packet then A.lastRequest = nil end
            requests[id] = nil
            table.remove(order, i)
        end
    end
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
        return nil, nil, L("No matching request in this session.")
    end
    if r.result then
        if r.result == packet then return 0, nil, nil, r end
        return nil, nil, L("A different result was already accepted for this request.")
    end
    local count = #fields - 4
    if replies[op] then
        if count ~= 2 and count ~= 3 then return nil end
    elseif count ~= (op == "suggest" and 3 or 1) then return nil end
    local language = codec.unhex(fields[4], 35)
    if not language or not codec.hasText(language) then return nil end
    local texts, seen = {}, {}
    for i = 1, count do
        local text = codec.unhex(fields[4 + i], 2048)
        if not text or not codec.hasText(text) or (op == "suggest" and seen[text]) then return nil end
        texts[i], seen[text] = text, true
    end
    r.result, r.texts = packet, texts
    if op == "translate_reply" then return 1, nil, nil, r end
    if r.row then r.row.result = A.operations[op] .. " · " .. table.concat(texts, " / ") end
    if op == "translate" or op == "explain" or replies[op] then
        A.addHistory({kind = op == "explain" and "E" or "T", id = source, requestID = id,
                      channel = r.row.channel, author = r.row.author, language = language, text = texts[1]})
        if op ~= "explain" then A.acknowledge(source) end
        if not replies[op] then return 1, nil, nil, r end
    end
    local first, last = 1, #texts
    if replies[op] then first, last = 2, 2 end
    local parts = 0
    for i = first, last do
        local label = (op == "suggest" and string.format(L("Option %d of %d"), i, count) or A.operations[op])
        if r.row then label = label .. " · " .. r.row.author end
        parts = parts + A.addDraft(texts[i], label)
    end
    return 1, math.max(1, #A.drafts - parts + 1), nil, r
end
