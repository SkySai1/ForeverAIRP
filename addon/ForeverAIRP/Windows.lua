local _, A = ...

local function label(parent, text, x, y)
    local font = parent:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    font:SetPoint("TOPLEFT", x, y)
    font:SetText(text)
    return font
end

local function button(parent, text, x, y, width, click)
    local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    b:SetSize(width, 24)
    b:SetPoint("BOTTOMLEFT", x, y)
    b:SetText(text)
    b:SetScript("OnClick", click)
    return b
end

local function window(name, title, w, h, x, y)
    local f = CreateFrame("Frame", name, UIParent, "BackdropTemplate")
    f:SetSize(w, h)
    f:SetPoint("CENTER", UIParent, "CENTER", x, y)
    f:SetBackdrop({bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background",
                   edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border", edgeSize = 14})
    f:SetClampedToScreen(true)
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", f.StopMovingOrSizing)
    label(f, title, 14, -12)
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

local chat = window("ForeverAIRPTranslations", "Переводы чата", 440, 265, -200, 125)
local draft = window("ForeverAIRPDraft", "Реплика для чата", 440, 165, -200, -105)
local transfer = window("ForeverAIRPTransfer", "Обмен с ассистентом", 450, 138, 150, 30)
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
    filter:SetText(selected and A.literal(selected) or "Все каналы")
    for _, row in ipairs(A.history) do
        if not selected or row.channel == selected then
            lines:AddMessage(A.literal(string.format("[%s] %s (%s): %s", row.channel, row.author, row.language, row.text)))
        end
    end
end

filter = button(chat, "Все каналы", 12, 10, 170, function()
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
    page:SetText(position .. " / " .. #A.drafts)
    draftText:SetText(A.drafts[position] or "")
    draftText:SetCursorPosition(0)
end

button(draft, "<", 12, 10, 40, function() showDraft(position - 1) end)
button(draft, ">", 56, 10, 40, function() showDraft(position + 1) end)
button(draft, "Вставить в чат", 105, 10, 155, function()
    local text = draftText:GetText():gsub("[%z\1-\31\127]", " ")
    local ok, err = A.insertDraft(text)
    page:SetText(ok and (position .. " / " .. #A.drafts) or err)
end)

local function openTransfer(outgoing)
    transfer:Show()
    field:SetText(outgoing and A.export() or "")
    if outgoing then
        local info = "Ctrl+C   •   В очереди: " .. #A.outbox
        if A.dropped > 0 then info = info .. "   •   Вытеснено: " .. A.dropped end
        status:SetText(info)
    else
        status:SetText("Вставьте пакет из ассистента (Ctrl+V) и нажмите «Принять».")
    end
    field:SetFocus()
    field:HighlightText()
end

local function receive()
    local count, newDraft = A.import(field:GetText())
    if not count then status:SetText("Некорректный пакет. Скопируйте результат в ассистенте."); return end
    renderChat()
    if newDraft then
        position = 0
        showDraft(newDraft)
        draft:Show()
    end
    if #A.history > 0 then chat:Show() end
    field:ClearFocus()
    transfer:Hide()
end

button(chat, "Экспорт", 187, 10, 78, function() openTransfer(true) end)
button(chat, "Импорт", 269, 10, 78, function() openTransfer(false) end)
button(chat, "Реплика", 351, 10, 78, function() draft:Show() end)
button(transfer, "Принять", 14, 10, 105, receive)
field:SetScript("OnEnterPressed", receive)

local events = CreateFrame("Frame")
for event in pairs(A.events) do
    if not C_EventUtils or not C_EventUtils.IsEventValid or C_EventUtils.IsEventValid(event) then
        events:RegisterEvent(event)
    end
end
events:SetScript("OnEvent", function(_, event, ...) A.capture(event, ...) end)

SLASH_FOREVERAIRP1 = "/fairp"
SlashCmdList.FOREVERAIRP = function(arg)
    if arg == "export" then openTransfer(true)
    elseif arg == "import" then openTransfer(false)
    elseif arg == "draft" then draft:Show()
    else chat:Show() end
end
