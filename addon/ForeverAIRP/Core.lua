local _, A = ...
local L = A.L

A.outbox, A.history, A.drafts, A.journal = {}, {}, {}, {}
A.dropped = 0
A.events = {
    CHAT_MSG_SAY = "SAY", CHAT_MSG_YELL = "YELL", CHAT_MSG_EMOTE = "EMOTE",
    CHAT_MSG_TEXT_EMOTE = "EMOTE", CHAT_MSG_GUILD = "GUILD", CHAT_MSG_OFFICER = "OFFICER",
    CHAT_MSG_PARTY = "PARTY", CHAT_MSG_PARTY_LEADER = "PARTY",
    CHAT_MSG_RAID = "RAID", CHAT_MSG_RAID_LEADER = "RAID", CHAT_MSG_RAID_WARNING = "RAID_WARNING",
    CHAT_MSG_INSTANCE_CHAT = "INSTANCE", CHAT_MSG_INSTANCE_CHAT_LEADER = "INSTANCE",
    CHAT_MSG_WHISPER = "WHISPER", CHAT_MSG_WHISPER_INFORM = "WHISPER_OUT",
    CHAT_MSG_CHANNEL = "CHANNEL",
    CHAT_MSG_MONSTER_SAY = "NPC_SAY", CHAT_MSG_MONSTER_YELL = "NPC_YELL",
    CHAT_MSG_MONSTER_WHISPER = "NPC_WHISPER", CHAT_MSG_MONSTER_EMOTE = "NPC_EMOTE",
    CHAT_MSG_RAID_BOSS_EMOTE = "BOSS_EMOTE", CHAT_MSG_RAID_BOSS_WHISPER = "BOSS_WHISPER",
}

local seq = 0
local session = string.format("%d-%d-%d", (GetServerTime or time)(), GetTime() * 1000, math.random(1000, 999999))
local seen, recent = {}, {}

function A.nextID()
    seq = seq + 1
    return session .. "-" .. seq
end

local function readable(value)
    return not (issecretvalue and issecretvalue(value)) and type(value) == "string"
end

local function clean(s)
    s = s:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""):gsub("|H.-|h(.-)|h", "%1")
    s = s:gsub("|T.-|t", ""):gsub("|A.-|a", ""):gsub("[%z\1-\31\127]", " ")
    return s:match("^%s*(.-)%s*$")
end

local function hasText(s)
    -- Lua 5.1 %s covers ASCII. Match Python str.strip() for Unicode space-only fields.
    local rest = s:gsub("\194[\133\160]", ""):gsub("\225\154\128", "")
                  :gsub("\226\128[\128-\138\168\169\175]", ""):gsub("\226\129\159", ""):gsub("\227\128\128", "")
    return rest:find("%S") ~= nil
end

local function hex(s)
    return (s:gsub(".", function(c) return string.format("%02x", c:byte()) end))
end

function A.export()
    if #A.outbox == 0 then return "" end
    local rows = {"FARP1"}
    for i = 1, math.min(8, #A.outbox) do
        local r = A.outbox[i]
        rows[#rows + 1] = table.concat({"C", r.id, hex(r.channel), hex(r.author), "", hex(r.text)}, ",")
    end
    return table.concat(rows, ";")
end

local function validUTF8(s)
    local i = 1
    while i <= #s do
        local a, b = s:byte(i, i + 1)
        local n = 1
        if a >= 128 then
            if a >= 194 and a <= 223 then n = 2
            elseif a >= 224 and a <= 239 then n = 3
            elseif a >= 240 and a <= 244 then n = 4
            else return false end
            if i + n - 1 > #s then return false end
            if (a == 224 and b < 160) or (a == 237 and b >= 160)
                or (a == 240 and b < 144) or (a == 244 and b >= 144) then return false end
            for j = i + 1, i + n - 1 do
                local c = s:byte(j)
                if c < 128 or c > 191 then return false end
            end
        end
        i = i + n
    end
    return true
end

local nativeLines = {}
local lastEvent, lastTime, lastViews

-- A chat filter runs once per chat frame. The event frame also captures lines from hidden channels.
function A.captureForFrame(view, event, text, author, _, fullName, _, _, _, _, baseName, _, lineID)
    local channel = A.events[event]
    if not channel or not readable(text) or not readable(author) then return end
    if (issecretvalue and issecretvalue(lineID)) or type(lineID) ~= "number" or lineID <= 0 then lineID = nil end
    if lineID and nativeLines[lineID] then return nativeLines[lineID] end
    if channel == "CHANNEL" then
        local name = readable(baseName) and baseName ~= "" and baseName or fullName
        if readable(name) and name ~= "" then channel = "CHANNEL:" .. clean(name) end
    end
    text, author = clean(text), clean(author)
    if channel:match("^NPC_") or channel:match("^BOSS_") then
        -- FrameXML expands the speaker placeholder in monster dialogue before displaying it.
        text = text:gsub("%%([%%s])", function(code) return code == "s" and author or "%" end)
    end
    if #text > 2048 or #author > 128 or #channel > 128 or not hasText(text) then return end
    if not validUTF8(text) or not validUTF8(author) or not validUTF8(channel) then return end
    local last = A.journal[#A.journal]
    -- Without a native ID, only share the current dispatch between different observers in this frame.
    local frameTime = not lineID and GetTime()
    if not lineID and lastViews and lastTime == frameTime and lastEvent == event and not lastViews[view] and
        last.text == text and last.author == author and last.channel == channel then
        lastViews[view] = true
        return last
    end
    if #A.outbox == 120 then
        table.remove(A.outbox, 1)
        A.dropped = A.dropped + 1
    end
    local row = {id = A.nextID(), channel = channel, author = author, text = text, lineID = lineID}
    A.outbox[#A.outbox + 1] = row
    if #A.journal == 120 then
        local old = table.remove(A.journal, 1)
        if old.lineID then nativeLines[old.lineID] = nil end
    end
    A.journal[#A.journal + 1] = row
    if lineID then nativeLines[lineID] = row end
    lastEvent, lastTime, lastViews = event, frameTime, not lineID and {[view] = true} or nil
    return row
end

function A.capture(event, ...)
    return A.captureForFrame(A, event, ...)
end

local function unhex(s, limit)
    if #s > limit * 2 or #s % 2 ~= 0 or s:find("[^%x]") then return nil end
    local value = s:gsub("..", function(pair) return string.char(tonumber(pair, 16)) end)
    if value:find("[%z\1-\31\127]") or not validUTF8(value) then return nil end
    return value
end

A.codec = {readable = readable, hasText = hasText, validUTF8 = validUTF8, hex = hex, unhex = unhex}

function A.literal(s)
    return (s:gsub("|", "||"))
end

-- WoW limits a chat line by bytes. Prefer word boundaries and count escaped pipes.
local function splitDraft(s)
    local parts = {}
    s = s:match("^%s*(.-)%s*$")
    while #A.literal(s) > 255 do
        local cut, bytes, space = 0, 0, nil
        for i, char in s:gmatch("()([%z\1-\127\194-\244][\128-\191]*)") do
            bytes = bytes + #A.literal(char)
            if bytes > 255 then break end
            cut = i + #char - 1
            if char == " " and i > 1 then space = i end
        end
        if space then cut = space end
        parts[#parts + 1] = s:sub(1, cut):gsub("%s+$", "")
        s = s:sub(cut + 1):gsub("^%s+", "")
    end
    if s ~= "" then parts[#parts + 1] = s end
    return parts
end

function A.addHistory(r)
    A.history[#A.history + 1] = r
    if #A.history > 200 then table.remove(A.history, 1) end
end

function A.acknowledge(id)
    for i, queued in ipairs(A.outbox) do
        if queued.id == id then table.remove(A.outbox, i); break end
    end
end

A.draftLabels = {}
function A.addDraft(text, label)
    local parts = splitDraft(text)
    for _, part in ipairs(parts) do
        A.drafts[#A.drafts + 1] = part
        A.draftLabels[#A.draftLabels + 1] = label or ""
        if #A.drafts > 200 then table.remove(A.drafts, 1); table.remove(A.draftLabels, 1) end
    end
    return #parts
end

local function apply(r)
    local key = r.kind .. ":" .. r.id
    if seen[key] then return false end
    seen[key] = true
    recent[#recent + 1] = key
    if #recent > 512 then seen[table.remove(recent, 1)] = nil end
    if r.kind == "T" then
        A.addHistory(r)
        A.acknowledge(r.id)
    else
        return true, A.addDraft(r.text)
    end
    return true
end

function A.import(packet)
    if #packet > 49152 or packet:sub(1, 6) ~= "FARP1;" then return nil end
    local rows = {}
    for line in (packet:sub(7) .. ";"):gmatch("(.-);") do
        local k, id, ch, au, lang, txt = line:match("^([TD]),([%w._-]+),([^,]*),([^,]*),([^,]*),([^,]*)$")
        if not k or #id > 80 or #rows == 8 then return nil end
        ch, au, lang, txt = unhex(ch, 128), unhex(au, 128), unhex(lang, 35), unhex(txt, 2048)
        if not ch or not au or not lang or not txt or not hasText(txt) or (k == "T" and not hasText(ch)) then
            return nil
        end
        rows[#rows + 1] = {kind = k, id = id, channel = ch, author = au, language = lang, text = txt}
    end
    local count, newParts = 0, 0
    for _, r in ipairs(rows) do
        local added, parts = apply(r)
        if added then count = count + 1 end
        newParts = newParts + (parts or 0)
    end
    return count, newParts > 0 and math.max(1, #A.drafts - newParts + 1) or nil
end

function A.insertDraft(text, requireEmpty)
    if not readable(text) or not hasText(text) then return nil, L("Choose a message.") end
    if not validUTF8(text) or text:find("[%z\1-\31\127]") then return nil, L("The reply must fit on one line.") end
    if text:match("^%s*/") then return nil, L("The message starts with a command. Edit it first.") end
    local plain = A.literal(text)
    local getActive = ChatFrameUtil and ChatFrameUtil.GetActiveWindow or ChatEdit_GetActiveWindow
    local openChat = ChatFrameUtil and ChatFrameUtil.OpenChat or ChatFrame_OpenChat
    if not getActive or not openChat then
        return nil, L("Chat input is unavailable.")
    end
    local box = getActive()
    local current = ""
    if box then
        current = box:GetText()
        if not readable(current) then return nil, L("Chat input text is unavailable.") end
    end
    if requireEmpty and current ~= "" then return nil, L("Send or clear the current chat input first.") end
    if current:match("^%s*/") or #current + #plain > 255 then
        return nil, L("Check the chat input and message length (255 bytes).")
    end
    if box then
        box:Insert(plain)
        box:SetFocus()
    else
        openChat(plain, SELECTED_CHAT_FRAME or DEFAULT_CHAT_FRAME)
    end
    return true
end

function A.insertReplyPart(text, index, requireEmpty)
    if not readable(text) or #text > 2048 or not validUTF8(text) or text:find("[%z\1-\31\127]") then
        return nil, L("The reply must be one line of at most 2048 bytes.")
    end
    local parts = #A.literal(text) > 255 and splitDraft(text) or {text}
    local ok, err = A.insertDraft(parts[index], requireEmpty or #parts > 1)
    if not ok then return nil, err end
    return #parts
end
