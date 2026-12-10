local addonName, A = ...
local ui = A.ui
local width, height = 386, 243
local panel = ui.window("ForeverAIRPTranslation", "Перевод чата", width, height, 0, 155, "TOP")
local settings = ui.window("ForeverAIRPSettings", "ForeverAIRP · Настройки", 268, 86, 0, 0)
settings:SetFrameStrata("DIALOG")

local caption = ui.label(panel, "Реплика из чата", 14, -35)
caption:SetSize(width - 28, 16)
caption:SetJustifyH("LEFT")
caption:SetWordWrap(false)
local status = ui.label(panel, "", 14, 9, "BOTTOMLEFT")
status:SetSize(width - 28, 30)
status:SetJustifyH("LEFT")

local function selectAll(field)
    field:SetFocus()
    field:HighlightText()
end

local function fill(field, text)
    field:SetText(text or "")
    field:SetCursorPosition(0)
    field:GetParent():SetVerticalScroll(0)
end

-- A multiline EditBox grows with its contents. Keep the viewport fixed and the whole text selectable.
local function textArea(name, y)
    local area = CreateFrame("Frame", nil, panel, BackdropTemplateMixin and "BackdropTemplate")
    area:SetSize(width - 28, 48)
    area:SetPoint("TOPLEFT", 14, y)
    area:SetBackdrop({bgFile = "Interface\\Buttons\\WHITE8X8", edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
                      edgeSize = 9, insets = {left = 2, right = 2, top = 2, bottom = 2}})
    area:SetBackdropColor(0.04, 0.04, 0.04, 0.86)
    local scroll = CreateFrame("ScrollFrame", nil, area)
    scroll:SetPoint("TOPLEFT", 6, -4)
    scroll:SetPoint("BOTTOMRIGHT", -6, 4)
    local field = CreateFrame("EditBox", name, scroll)
    field:SetSize(width - 40, 40)
    field:SetMultiLine(true)
    field:SetAutoFocus(false)
    field:SetFontObject(ChatFontNormal)
    field:SetMaxLetters(49152)
    field:SetScript("OnEscapePressed", field.ClearFocus)
    field:SetScript("OnEnterPressed", field.ClearFocus)
    scroll:SetScrollChild(field)
    scroll:EnableMouse(true)
    scroll:SetScript("OnMouseDown", function() selectAll(field) end)
    scroll:EnableMouseWheel(true)
    scroll:SetScript("OnMouseWheel", function(self, delta)
        self:SetVerticalScroll(math.max(0, math.min(self:GetVerticalScrollRange(), self:GetVerticalScroll() - 24 * delta)))
    end)
    field:SetScript("OnCursorChanged", function(_, _, yOffset, _, lineHeight)
        local top, viewHeight = scroll:GetVerticalScroll(), scroll:GetHeight()
        if -yOffset < top then scroll:SetVerticalScroll(-yOffset)
        elseif -yOffset + lineHeight > top + viewHeight then scroll:SetVerticalScroll(-yOffset + lineHeight - viewHeight) end
    end)
    return field, area
end

local source = textArea("ForeverAIRPSourceText", -52)
ui.label(panel, "Перевод", 14, -136)
local translation = textArea("ForeverAIRPTranslationText", -152)
local replyCaption = ui.label(panel, "Ответ", 14, -207)
local reply, replyArea = textArea("ForeverAIRPReplyText", -224)
local selected, sourceText = nil, ""

local function renderResult()
    local req = selected and selected.panelRequest
    local texts = req and req.texts
    fill(translation, texts and texts[1])
    fill(reply, texts and texts[2])
    if texts and texts[2] then
        replyCaption:SetText(A.operations[req.op])
        replyCaption:Show(); replyArea:Show()
        panel:SetHeight(height + 72)
    else
        replyCaption:Hide(); replyArea:Hide()
        panel:SetHeight(height)
    end
end

function A.refreshTranslation(req)
    if selected and selected.panelRequest == req then
        sourceText = selected.text
        fill(source, sourceText)
        renderResult()
        status:SetText("Готово. Выделите текст и нажмите Ctrl+C.")
    end
end

local function prepare(op)
    local req, err = A.prepareRequest(op, selected, nil, true)
    if not req then
        if selected then selected.panelRequest = nil end
        sourceText = selected and selected.text or ""
        fill(source, sourceText)
        renderResult()
        status:SetText(err)
        return
    end
    selected.panelRequest, req.fromPanel = req, true
    sourceText = req.packet
    fill(source, sourceText)
    renderResult()
    selectAll(source)
    status:SetText(A.operations[op] .. " · Ctrl+C для запроса, Ctrl+V после сигнала.")
end

local actions = {}
for i, action in ipairs({{"Перевести", "translate"}, {"Ответить", "reply"}, {"Ответить RP", "reply_rp"}}) do
    local op = action[2]
    actions[i] = ui.button(panel, action[1], 13 + (i - 1) * 121, -105, 117, function() prepare(op) end, "TOPLEFT")
    actions[i]:Disable()
end

function A.selectLine(row)
    selected, sourceText = row, row.text
    caption:SetText(A.literal("[" .. row.channel .. "] " .. row.author))
    fill(source, sourceText)
    for _, action in ipairs(actions) do action:Enable() end
    renderResult()
    status:SetText("Выберите действие для этой реплики.")
    panel:Show()
end

function A.expiredLine()
    panel:Show()
    status:SetText("Эта реплика уже выбыла из журнала. Выберите другую строку чата.")
end

local function pasted(field, userInput)
    if not userInput then return end
    local packet = field:GetText()
    local count, err, req = A.receivePacket(packet, false)
    if count and req and selected and selected.panelRequest == req then
        selectAll(req.texts[2] and reply or translation)
        status:SetText("Текст выделен. Ctrl+C — скопировать, Ctrl+V — вставить в чат.")
    else
        if field == source then fill(source, sourceText) end
        renderResult()
        field:HighlightText()
        if count and req and req.fromPanel then err = "Результат сохранён для другой реплики или действия." end
        status:SetText(err or "Результат принят.")
    end
end

for _, field in ipairs({source, translation, reply}) do
    field:SetScript("OnTextChanged", pasted)
    field:SetScript("OnEditFocusGained", function(self) self:HighlightText() end)
end
renderResult()
status:SetText("Нажмите на перо рядом с репликой в чате.")

function A.openTranslation() panel:Show() end
function A.openSettings() settings:Show() end
function A.focusResult()
    panel:Show()
    selectAll(translation)
    status:SetText("Вставьте результат из ассистента (Ctrl+V).")
end
function A.exportTranslation()
    panel:Show()
    if not selected and #A.journal > 0 then A.selectLine(A.journal[#A.journal]) end
    prepare("translate")
end

local visible = CreateFrame("CheckButton", nil, settings, "UICheckButtonTemplate")
visible:SetSize(26, 26)
visible:SetPoint("TOPLEFT", 12, -38)
visible:SetHitRectInsets(0, -208, 0, 0)
ui.label(visible, "Показывать окно перевода", 31, -7)
visible:SetScript("OnClick", function(self)
    if self:GetChecked() then panel:Show() else panel:Hide() end
end)

local db
local function placePanel(x, y)
    panel:ClearAllPoints()
    panel:SetPoint("TOPLEFT", UIParent, "TOPLEFT", x, y)
end
local function saveVisibility()
    visible:SetChecked(panel:IsShown())
    if db then db.shown = panel:IsShown() end
end
panel:SetScript("OnShow", saveVisibility)
panel:SetScript("OnHide", function()
    source:ClearFocus(); translation:ClearFocus(); reply:ClearFocus()
    saveVisibility()
end)
panel:SetScript("OnDragStop", function(self)
    self:StopMovingOrSizing()
    local left, top = self:GetLeft(), self:GetTop()
    if db and left and top then
        db.x, db.y = left - UIParent:GetLeft(), top - UIParent:GetTop()
        placePanel(db.x, db.y)
    end
    self:SetUserPlaced(false)
end)

A.quill = "Interface\\Icons\\INV_Inscription_Tradeskill01"
local function minimapButton()
    if not Minimap or ForeverAIRPMinimapButton then return end
    local b = CreateFrame("Button", "ForeverAIRPMinimapButton", Minimap)
    b:SetSize(32, 32)
    b:SetPoint("TOPLEFT", Minimap, "TOPLEFT", 4, -4)
    b:SetFrameLevel(Minimap:GetFrameLevel() + 8)
    local icon = b:CreateTexture(nil, "ARTWORK")
    icon:SetSize(20, 20)
    icon:SetPoint("TOPLEFT", 6, -5)
    icon:SetTexture(A.quill)
    local ring = b:CreateTexture(nil, "OVERLAY")
    ring:SetSize(53, 53)
    ring:SetPoint("TOPLEFT")
    ring:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")
    b:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")
    b:SetScript("OnClick", function()
        if settings:IsShown() then settings:Hide() else settings:Show() end
    end)
    b:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_LEFT")
        GameTooltip:SetText("ForeverAIRP · Настройки")
        GameTooltip:Show()
    end)
    b:SetScript("OnLeave", function() GameTooltip:Hide() end)
end

local loader = CreateFrame("Frame")
loader:RegisterEvent("ADDON_LOADED")
loader:SetScript("OnEvent", function(self, event, name)
    if event == "ADDON_LOADED" then
        if name ~= addonName then return end
        self:UnregisterEvent(event)
        if type(ForeverAIRPDB) ~= "table" then ForeverAIRPDB = {} end
        db = ForeverAIRPDB
        if type(db.x) == "number" and type(db.y) == "number" then
            placePanel(db.x, db.y)
        end
        if db.shown ~= false then panel:Show() end
        saveVisibility()
        if not Minimap then self:RegisterEvent("PLAYER_LOGIN") end
    else
        self:UnregisterEvent(event)
    end
    minimapButton()
end)
