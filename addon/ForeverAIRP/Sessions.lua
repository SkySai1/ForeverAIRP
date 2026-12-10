local _, A = ...
local hex = A.codec.hex

function A.newComposition(body)
    return {own = true, body = body or ""}
end

function A.newConversation(share)
    return {id = A.nextID(), share = share, entries = {}, byID = {}, composition = A.newComposition()}
end

local function addEntry(session, row)
    local entry = {row = row, index = #session.entries + 1}
    session.entries[entry.index], session.byID[row.id] = entry, entry
    return entry
end

function A.selectConversationLine(session, row)
    session.composing = false
    session.selected = session.byID[row.id] or addEntry(session, row)
    return session.selected
end

function A.recordComposition(session, author, text)
    local draft = session.composition
    if draft.turn then
        draft.turn.row.author, draft.turn.row.text = author, text
    else
        -- The player chooses the actual channel in the chat editor.
        draft.turn = addEntry(session, {id = A.nextID(), channel = "OUTGOING", author = author, text = text})
    end
end

-- Keep the newest whole turns that fit, in conversation order. The current line is sent separately.
function A.sessionSuffix(session, row, budget)
    local current = row and session.byID[row.id] or session.composition.turn
    local total = current and current.index - 1 or #session.entries
    -- Standalone drafts return one text, which assistants with S1 session support already understand.
    local marker = row and ",S2," or ",S1,"
    local prefix = marker .. session.id .. (session.share and ",1" or ",0")
    if not session.share then return prefix, 0, total end
    local turns, size = {}, #prefix
    for i = total, 1, -1 do
        local entry = session.entries[i]
        local line = entry.row
        local reply = entry.accepted or entry.suggested or ""
        local speaker = entry.acceptedBy or entry.suggestedBy or ""
        local turn = table.concat({"", line.id, hex(line.channel), hex(line.author), hex(line.text),
                                   hex(speaker), hex(reply)}, ",")
        if size + #turn > budget then break end
        size = size + #turn
        turns[#turns + 1] = turn
    end
    local ordered = {prefix}
    for i = #turns, 1, -1 do ordered[#ordered + 1] = turns[i] end
    return table.concat(ordered), #turns, total
end
