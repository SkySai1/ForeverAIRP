local _, A = ...
local L = A.L
local ui = A.ui
local width, pad, gap = 448, 16, 12
local column = (width - 2 * pad - gap) / 2
local right = pad + column + gap
local p = {height = 436, actions = {}, tabs = {}}
A.translationUI = p

local panel = ui.window("ForeverAIRPTranslation", L("Chat translation"), width, p.height, 0, 155, "TOP")
panel:SetBackdrop({bgFile = "Interface\\Buttons\\WHITE8X8", edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
                   edgeSize = 14, insets = {left = 3, right = 3, top = 3, bottom = 3}})
panel:SetBackdropColor(0.085, 0.075, 0.065, 0.98)
p.panel = panel
p.body = CreateFrame("Frame", nil, panel)
p.body:SetAllPoints(panel)
local form = CreateFrame("Frame", nil, p.body)
form:SetPoint("TOPLEFT", p.body, "TOPLEFT", 0, -28)
form:SetPoint("BOTTOMRIGHT", p.body, "BOTTOMRIGHT")
p.form = form

local function flatButton(parent, text, x, y, w)
    local b = CreateFrame("Button", nil, parent)
    b:SetSize(w, 24)
    b:SetPoint("TOPLEFT", x, y)
    local hover = b:CreateTexture(nil, "HIGHLIGHT")
    hover:SetAllPoints()
    hover:SetColorTexture(0.8, 0.62, 0.35, 0.17)
    b.label = b:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    b.label:SetPoint("CENTER")
    b:SetFontString(b.label)
    b:SetText(text)
    return b
end

local function tabButton(text, x, y, w)
    local tab = flatButton(p.body, text, x, y, w)
    tab.mark = tab:CreateTexture(nil, "ARTWORK")
    tab.mark:SetPoint("BOTTOMLEFT", 4, 0)
    tab.mark:SetPoint("BOTTOMRIGHT", -4, 0)
    tab.mark:SetHeight(2)
    tab.mark:SetColorTexture(1, 0.79, 0.32, 1)
    return tab
end

function p.markSelected(button, selected)
    if selected then
        button.mark:Show()
        button:LockHighlight()
        button.label:SetTextColor(1, 0.82, 0.36)
    else
        button.mark:Hide()
        button:UnlockHighlight()
        button.label:SetTextColor(0.84, 0.83, 0.80)
    end
end

local function selectAll(field)
    field:SetFocus()
    field:HighlightText()
end
p.selectAll = selectAll

local function setEditable(field, editable)
    field.editable = editable
    if editable then field.area:SetBackdropBorderColor(0.85, 0.65, 0.32)
    else field.area:SetBackdropBorderColor(0.52, 0.51, 0.48) end
end

local function textArea(name, x, y, w, h, role, parent)
    local area = CreateFrame("Frame", nil, parent or form, BackdropTemplateMixin and "BackdropTemplate")
    area:SetSize(w, h)
    area:SetPoint("TOPLEFT", x, y)
    area:SetBackdrop({bgFile = "Interface\\Buttons\\WHITE8X8", edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
                      edgeSize = 9, insets = {left = 2, right = 2, top = 2, bottom = 2}})
    area:SetBackdropColor(0.035, 0.035, 0.035, 1)
    local scroll
    if role ~= "packet" then
        scroll = CreateFrame("ScrollFrame", nil, area)
        scroll:SetPoint("TOPLEFT", 6, -4)
        scroll:SetPoint("BOTTOMRIGHT", -6, 4)
    end
    local field = CreateFrame("EditBox", name, scroll or area)
    field.area = area
    setEditable(field, role == "edit")
    field:SetMultiLine(scroll ~= nil)
    field:SetWidth(w - 12)
    field:SetAutoFocus(false)
    field:SetFontObject(role == "packet" and GameFontHighlightSmall or ChatFontNormal)
    field:SetMaxLetters(49152)
    field:SetScript("OnEscapePressed", field.ClearFocus)
    field:SetScript("OnEnterPressed", field.ClearFocus)
    field:SetScript("OnEditFocusGained", function(self) if not self.editable then self:HighlightText() end end)
    if scroll then
        field.viewport = scroll
        scroll:SetScrollChild(field)
        scroll:EnableMouse(true)
        scroll:SetScript("OnMouseDown", function() field:SetFocus() end)
        scroll:EnableMouseWheel(true)
        local function wheel(_, delta)
            scroll:SetVerticalScroll(math.max(0, math.min(scroll:GetVerticalScrollRange(), scroll:GetVerticalScroll() - 24 * delta)))
        end
        scroll:SetScript("OnMouseWheel", wheel)
        field:EnableMouseWheel(true)
        field:SetScript("OnMouseWheel", wheel)
        local function clipMouse(self)
            local top = self:GetVerticalScroll()
            field:SetHitRectInsets(0, 0, top, math.max(0, field:GetHeight() - top - self:GetHeight()))
        end
        scroll:SetScript("OnScrollRangeChanged", clipMouse)
        scroll:SetScript("OnVerticalScroll", clipMouse)
        field:SetScript("OnCursorChanged", function(_, _, yOffset, _, lineHeight)
            local top, view = scroll:GetVerticalScroll(), scroll:GetHeight()
            if -yOffset < top then scroll:SetVerticalScroll(-yOffset)
            elseif -yOffset + lineHeight > top + view then scroll:SetVerticalScroll(-yOffset + lineHeight - view) end
        end)
    else
        field:SetHeight(h - 8)
        field:SetPoint("LEFT", area, "LEFT", 6, 0)
    end
    return field
end

p.history = flatButton(panel, L("History"), width - 146, -6, 74)
p.minimize = flatButton(panel, "–", width - 67, -6, 28)
p.share = CreateFrame("CheckButton", "ForeverAIRPShareHistory", p.body, "UICheckButtonTemplate")
p.share:SetSize(22, 22)
p.share:SetPoint("TOPLEFT", width - 308, -7)
p.share:SetHitRectInsets(0, -126, 0, 0)
local shareLabel = ui.label(p.share, L("Include history"), 23, -4)
shareLabel:SetTextColor(0.88, 0.85, 0.77)

local tabSpacing = 80
for i = 1, 3 do
    p.tabs[i] = tabButton("", pad + (i - 1) * tabSpacing, -35, tabSpacing - 4)
end
p.add = flatButton(p.body, "+", pad, -35, 25)
p.back = flatButton(p.body, "<", width - 165, -35, 24)
p.forward = flatButton(p.body, ">", width - 139, -35, 24)
p.delete = flatButton(p.body, L("Delete session"), width - pad - 96, -35, 96)
function p.placeAdd(visibleTabs)
    p.add:ClearAllPoints()
    p.add:SetPoint("TOPLEFT", pad + visibleTabs * tabSpacing, -35)
end
local rule = p.body:CreateTexture(nil, "ARTWORK")
rule:SetPoint("TOPLEFT", pad, -63)
rule:SetSize(width - pad * 2, 1)
rule:SetColorTexture(0.60, 0.51, 0.39, 0.6)
ui.label(p.body, L("Mode"), pad, -74)
p.chatMode = tabButton(L("Chat message"), pad + 54, -67, 144)
p.ownMode = tabButton(L("My message"), pad + 202, -67, 144)
p.emptyTitle = ui.label(p.body, L("Select a message in game chat"), 0, 0, "CENTER")
p.caption = ui.label(form, "", pad, -73)
p.caption:SetSize(width - 2 * pad, 16)
p.caption:SetJustifyH("LEFT")
p.caption:SetWordWrap(false)

local function fieldLabel(text, x, y, parent)
    local label = ui.label(parent or form, text, x, y)
    label:SetTextColor(0.90, 0.87, 0.80)
    return label
end
p.sourceLabel = fieldLabel(L("Source message"), pad, -96)
p.translationLabel = fieldLabel(L("Message translation"), right, -96)
p.source = textArea("ForeverAIRPSourceText", pad, -114, column, 60)
p.translation = textArea("ForeverAIRPTranslationText", right, -114, column, 60)
local actionWidth = (width - 2 * pad - 16) / 3
for i, action in ipairs({{L("Translate"), "translate"}, {L("Compose reply"), "reply"}, {L("Compose RP reply"), "reply_rp"}}) do
    local b = ui.button(form, action[1], pad + (i - 1) * (actionWidth + 8), -182, actionWidth, nil, "TOPLEFT")
    b.op = action[2]
    p.actions[i] = b
end
fieldLabel(L("Request"), pad, -220)
p.technical = textArea("ForeverAIRPRequestText", pad + 58, -214, width - 2 * pad - 58, 25, "packet")
local replyFields = CreateFrame("Frame", nil, form)
replyFields:SetAllPoints(form)
fieldLabel(L("Reply"), pad, -253, replyFields)
fieldLabel(L("Reply translation"), right, -253, replyFields)
p.reply = textArea("ForeverAIRPReplyText", pad, -271, column, 66, "edit", replyFields)
p.replyTranslation = textArea("ForeverAIRPReplyTranslationText", right, -271, column, 66, nil, replyFields)
p.send = ui.button(form, L("Insert into chat"), pad, -344, column, nil, "TOPLEFT")
p.review = flatButton(form, L("Translate reply"), right, -344, column)
p.writeNext = flatButton(form, L("Write another"), right, -344, column)
p.status = ui.label(p.body, "", pad, 7, "BOTTOMLEFT")
p.status:SetSize(width - 2 * pad, 30)
p.status:SetJustifyH("LEFT")
p.status:SetTextColor(0.87, 0.86, 0.81)

local function place(widget, x, y)
    widget:ClearAllPoints()
    widget:SetPoint("TOPLEFT", x, y)
end

function p.setComposeMode(composing)
    if p.composing == composing then return end
    p.composing = composing
    p.markSelected(p.chatMode, not composing)
    p.markSelected(p.ownMode, composing)
    panel.titleLabel:SetText(composing and L("My message") or L("Chat translation"))
    p.sourceLabel:SetText(composing and L("Your text") or L("Source message"))
    p.translationLabel:SetText(composing and L("Translation for chat") or L("Message translation"))
    setEditable(p.source, composing)
    setEditable(p.translation, composing)
    local translate, second = p.actions[1], p.actions[2]
    translate.op = composing and "draft" or "translate"
    second.op = composing and "draft_rp" or "reply"
    second:SetText(composing and L("Translate RP") or L("Compose reply"))
    local buttonWidth = composing and column or actionWidth
    translate:SetWidth(buttonWidth)
    second:SetWidth(buttonWidth)
    place(second, composing and right or pad + actionWidth + 8, -182)
    local fieldWidth = composing and width - 2 * pad or column
    place(p.sourceLabel, pad, composing and -73 or -96)
    place(p.source.area, pad, composing and -91 or -114)
    p.source.area:SetSize(fieldWidth, composing and 83 or 60)
    p.source:SetWidth(fieldWidth - 12)
    p.translation.area:SetSize(fieldWidth, composing and 66 or 60)
    p.translation:SetWidth(fieldWidth - 12)
    place(p.translationLabel, composing and pad or right, composing and -253 or -96)
    place(p.translation.area, composing and pad or right, composing and -271 or -114)
    if composing then
        replyFields:Hide()
        p.actions[3]:Hide()
    else
        replyFields:Show()
        p.actions[3]:Show()
    end
end
