local _, A = ...
local L = A.L

local function label(parent, text, x, y, anchor)
    local font = parent:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    font:SetPoint(anchor or "TOPLEFT", x, y)
    font:SetText(text)
    return font
end

local function button(parent, text, x, y, width, click, anchor)
    local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    b:SetSize(width, 24)
    b:SetPoint(anchor or "BOTTOMLEFT", x, y)
    b:SetText(text)
    b:SetScript("OnClick", click)
    return b
end

local function window(name, title, w, h, x, y, anchor)
    local f = CreateFrame("Frame", name, UIParent, BackdropTemplateMixin and "BackdropTemplate")
    f:SetSize(w, h)
    f:SetPoint(anchor or "CENTER", UIParent, "CENTER", x, y)
    f:SetBackdrop({bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background",
                   edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border", edgeSize = 14})
    f:SetClampedToScreen(true)
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", f.StopMovingOrSizing)
    f.titleLabel = label(f, title, 14, -12)
    local close = CreateFrame("Button", nil, f, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT")
    close:SetScript("OnClick", function() f:Hide() end)
    table.insert(UISpecialFrames, name)
    f:Hide()
    return f
end

local function edit(parent, x, y, width, height)
    local e = CreateFrame("EditBox", nil, parent, "InputBoxTemplate")
    e:SetSize(width, height)
    e:SetPoint("TOPLEFT", x, y)
    e:SetAutoFocus(false)
    e:SetFontObject(ChatFontNormal)
    e:SetScript("OnEscapePressed", e.ClearFocus)
    return e
end

A.ui = {label = label, button = button, window = window}

local chat = window("ForeverAIRPTranslations", L("Chat translations"), 440, 265, -200, 125)
local draft = window("ForeverAIRPDraft", L("Message for chat"), 440, 165, -200, -105)
local transfer = window("ForeverAIRPTransfer", L("Assistant exchange"), 450, 138, 150, 30)
local journal = window("ForeverAIRPJournal", L("Message journal"), 560, 440, 0, 40)
transfer:SetFrameStrata("DIALOG")
local status = label(transfer, "", 14, -38)
local field = edit(transfer, 18, -62, 414, 26)
field:SetMaxLetters(49152)

local lines = CreateFrame("ScrollingMessageFrame", nil, chat)
lines:SetPoint("TOPLEFT", 14, -38)
lines:SetPoint("BOTTOMRIGHT", -14, 44)
lines:SetFontObject(ChatFontNormal)
lines:SetJustifyH("LEFT")
lines:SetFading(false)
lines:SetMaxLines(200)
lines:EnableMouseWheel(true)
lines:SetScript("OnMouseWheel", function(self, delta)
    if delta > 0 then self:ScrollUp() else self:ScrollDown() end
end)

local selected, filter
local function renderChat()
    lines:Clear()
    filter:SetText(selected and A.literal(selected) or L("All channels"))
    for _, row in ipairs(A.history) do
        if not selected or row.channel == selected then
            local prefix = row.kind == "E" and L("Explanation · ") or ""
            lines:AddMessage(A.literal(string.format("%s[%s] %s (%s): %s", prefix, row.channel, row.author, row.language, row.text)))
        end
    end
end

filter = button(chat, L("All channels"), 12, 10, 170, function()
    local keys, channels = {}, {}
    for _, row in ipairs(A.history) do
        if not keys[row.channel] then channels[#channels + 1] = row.channel; keys[row.channel] = true end
    end
    table.sort(channels)
    local nextChannel = channels[1]
    for i, channel in ipairs(channels) do
        if channel == selected then nextChannel = channels[i + 1]; break end
    end
    selected = nextChannel
    renderChat()
end)

local position = 0
local page = label(draft, "0 / 0", 18, -40)
local draftText = edit(draft, 18, -62, 400, 50)
draftText:SetMultiLine(true)
draftText:SetMaxLetters(2048)
draftText:SetScript("OnTextChanged", function(self, userInput)
    if userInput and A.drafts[position] then A.drafts[position] = self:GetText() end
end)
local function showDraft(i)
    position = math.min(#A.drafts, math.max(1, i))
    local name = A.draftLabels[position] or ""
    page:SetText(position .. " / " .. #A.drafts .. (name ~= "" and "   " .. A.literal(name) or ""))
    draftText:SetText(A.drafts[position] or "")
    draftText:SetCursorPosition(0)
end

button(draft, "<", 12, 10, 40, function() showDraft(position - 1) end)
button(draft, ">", 56, 10, 40, function() showDraft(position + 1) end)
button(draft, L("Insert in chat"), 105, 10, 155, function()
    local text = draftText:GetText():gsub("[%z\1-\31\127]", " ")
    local ok, err = A.insertDraft(text)
    page:SetText(ok and (position .. " / " .. #A.drafts) or err)
end)

local allowLegacy, receiveOnPaste = false, false
local function openTransfer(packet, info, legacy, immediate)
    allowLegacy, receiveOnPaste = legacy, immediate
    transfer:Show()
    field:SetText(packet or "")
    status:SetText(info or L("Paste the result (Ctrl+V) and click Accept."))
    field:SetFocus()
    field:HighlightText()
end

function A.openResultTransfer()
    openTransfer(nil, L("Paste the assistant's result (Ctrl+V)."), false, true)
end

local selectedRow, followLatest = nil, true
local pageStart, pageSize, entries = 1, 5, {}
local detail = CreateFrame("ScrollingMessageFrame", nil, journal)
detail:SetPoint("TOPLEFT", 18, -194)
detail:SetPoint("BOTTOMRIGHT", -18, 147)
detail:SetFontObject(ChatFontNormal)
detail:SetJustifyH("LEFT")
detail:SetFading(false)
detail:EnableMouseWheel(true)
detail:SetScript("OnMouseWheel", lines:GetScript("OnMouseWheel"))

local function preview(s)
    if #s <= 84 then return s end
    local last = 85
    while s:byte(last) >= 128 and s:byte(last) < 192 do last = last - 1 end
    return s:sub(1, last - 1) .. "…"
end

local function renderJournal()
    if followLatest then selectedRow = A.journal[#A.journal] end
    local index
    for i, row in ipairs(A.journal) do if row == selectedRow then index = i; break end end
    if not index then selectedRow = nil end
    pageStart = 1 + pageSize * math.floor((math.max(1, index or #A.journal) - 1) / pageSize)
    for i, b in ipairs(entries) do
        local row = A.journal[pageStart + i - 1]
        if row then
            local prefix = row == selectedRow and "> " or ""
            b:SetText(prefix .. A.literal(preview("[" .. row.channel .. "] " .. row.author .. " · " .. row.text)))
            b:Show()
        else b:Hide() end
    end
    detail:Clear()
    if selectedRow then
        detail:AddMessage(A.literal(selectedRow.text))
        if selectedRow.result then detail:AddMessage(A.literal(selectedRow.result)) end
    else
        detail:AddMessage(#A.journal == 0 and L("Waiting for player and NPC messages.") or L("No context message selected."))
    end
end

local function choose(index)
    selectedRow, followLatest = A.journal[index], false
    renderJournal()
end
for i = 1, pageSize do
    local offset = i - 1
    entries[i] = button(journal, "", 14, 380 - 25 * offset, 532, function() choose(pageStart + offset) end)
end
button(journal, "<", 14, 249, 40, function() choose(math.max(1, pageStart - pageSize)) end)
button(journal, ">", 58, 249, 40, function() choose(math.min(#A.journal, pageStart + pageSize)) end)
button(journal, L("Without context"), 105, 249, 195, function() choose(0) end)
button(journal, L("Latest"), 307, 249, 115, function() followLatest = true; renderJournal() end)

label(journal, L("My message text"), 18, -301)
local ownText = edit(journal, 19, -321, 522, 24)
ownText:SetMaxLetters(2048)
local function request(op)
    local packet, err = A.request(op, selectedRow, op == "draft" and ownText:GetText() or "")
    openTransfer(packet, err or ("Ctrl+C · " .. A.operations[op] .. L(" · Paste the result after the sound.")))
end
button(journal, L("Translate"), 14, 59, 102, function() request("translate") end)
button(journal, L("Explain"), 120, 59, 104, function() request("explain") end)
button(journal, L("Reply options"), 228, 59, 140, function() request("suggest") end)
button(journal, L("My message"), 372, 59, 111, function() request("draft") end)
button(journal, L("Voice"), 487, 59, 60, function() request("voice") end)
button(journal, L("Paste result"), 14, 17, 151, function() openTransfer() end)
button(journal, L("Retry request"), 169, 17, 143, function()
    openTransfer(A.lastRequest, A.lastRequest and L("Ctrl+C · Resend request.") or L("Choose an operation first."))
end)
button(journal, L("Translations"), 316, 17, 108, function() renderChat(); chat:Show() end)
button(journal, L("Drafts"), 428, 17, 119, function() draft:Show() end)

local function openJournal()
    renderJournal()
    journal:Show()
end

function A.refreshJournal()
    if journal:IsShown() then renderJournal() end
end

local function legacyExport()
    openTransfer(A.export(), L("Ctrl+C · Queued: ") .. #A.outbox .. L(" · Dropped: ") .. A.dropped, true)
end

function A.receivePacket(packet, legacy)
    if not legacy and A.codec.readable(packet) and packet:sub(1, 6) == "FARP1;" then
        return nil, L("For a FARP1 packet, open /fairp legacyimport.")
    end
    local count, newDraft, err, req = A.import(packet)
    if not count then return nil, err or L("Copy the finished result in the assistant.") end
    renderChat()
    A.refreshJournal()
    if req and req.fromPanel then
        if newDraft and not draft:IsShown() then showDraft(newDraft) end
        A.refreshTranslation(req)
    elseif newDraft then
        showDraft(newDraft); draft:Show()
    elseif #A.history > 0 then
        chat:Show()
    end
    return count, nil, req
end

local function receive()
    local count, err = A.receivePacket(field:GetText(), allowLegacy)
    if not count then
        status:SetText(err)
        field:SetFocus()
        field:HighlightText()
        return
    end
    field:ClearFocus()
    transfer:Hide()
end

button(chat, L("Journal"), 187, 10, 78, openJournal)
button(chat, L("Import"), 269, 10, 78, function() openTransfer() end)
button(chat, L("Message"), 351, 10, 78, function() draft:Show() end)
button(transfer, L("Accept"), 14, 10, 105, receive)
field:SetScript("OnEnterPressed", receive)
field:SetScript("OnTextChanged", function(_, userInput)
    if receiveOnPaste and userInput then receive() end
end)

SLASH_FOREVERAIRP1 = "/fairp"
SlashCmdList.FOREVERAIRP = function(arg)
    if arg == "settings" then A.openSettings()
    elseif arg == "journal" then openJournal()
    elseif arg == "export" then A.exportTranslation()
    elseif arg == "legacy" then legacyExport()
    elseif arg == "legacyimport" then openTransfer(nil, L("Paste a manual FARP1 packet and click Accept."), true)
    elseif arg == "import" then A.focusResult()
    elseif arg == "draft" then draft:Show()
    elseif arg == "history" then renderChat(); chat:Show()
    else A.openTranslation() end
end
