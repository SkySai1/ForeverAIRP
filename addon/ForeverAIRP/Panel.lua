local _, A = ...
local ui, p = A.ui, A.translationUI
local panel, status = p.panel, p.status
local source, technical, translation, reply = p.source, p.technical, p.translation, p.reply
local replyTranslation = p.replyTranslation
local fields = {source, technical, translation, reply, replyTranslation}

local sessions, active, collapsed, hiding = {}, nil, false, false
local historyTip = "В истории сохраняется ответ ИИ. Кнопка «Отправить в чат» заменяет его текстом из поля «Ответ» на момент вставки."
local function tooltip(widget, text)
    widget:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:SetText(type(text) == "function" and text() or text, 1, 1, 1, 1, true)
        GameTooltip:Show()
    end)
    widget:SetScript("OnLeave", function() GameTooltip:Hide() end)
end

local function fill(field, text)
    text = text or ""
    if field:GetText() == text then return end
    field:SetText(text)
    field:SetCursorPosition(0)
    if field.viewport then field.viewport:SetVerticalScroll(0) end
end

local history = ui.window("ForeverAIRPConversationHistory", "История общения", 410, 294, 245, 50)
local historyTitle = ui.label(history, "", 14, -37)
local lines = CreateFrame("ScrollingMessageFrame", "ForeverAIRPConversationLines", history)
lines:SetPoint("TOPLEFT", 14, -58)
lines:SetPoint("BOTTOMRIGHT", -14, 56)
lines:SetFontObject(ChatFontNormal)
lines:SetJustifyH("LEFT")
lines:SetFading(false)
lines:EnableMouseWheel(true)
lines:SetScript("OnMouseWheel", function(self, delta)
    if delta > 0 then self:ScrollUp() else self:ScrollDown() end
end)
local hint = ui.label(history, historyTip, 14, 9, "BOTTOMLEFT")
hint:SetSize(382, 39)
hint:SetJustifyH("LEFT")
local function renderHistory()
    if not history:IsShown() or not active then return end
    historyTitle:SetText("Сеанс " .. active.number)
    lines:Clear()
    lines:SetMaxLines(math.max(10, #active.entries * 2 + 1))
    for _, entry in ipairs(active.entries) do
        local row, speaker = entry.row, entry.row.author
        if row.channel == "WHISPER_OUT" then
            speaker = (entry.player or A.characterName() or "Вы") .. " → " .. speaker
        end
        lines:AddMessage(A.literal(speaker .. " · " .. row.text))
        local answer = entry.accepted or entry.suggested
        if answer then
            lines:AddMessage(A.literal((entry.acceptedBy or entry.suggestedBy) .. " · " .. answer), 0.72, 0.88, 1)
        end
    end
    if #active.entries == 0 then lines:AddMessage("В этом сеансе пока нет реплик.") end
end

local tabs = p.tabs
local function enable(button, value)
    if value then button:Enable() else button:Disable() end
end
local function show(widget, value)
    if value then widget:Show() else widget:Hide() end
end
local function clearFocus()
    for _, field in ipairs(fields) do field:ClearFocus() end
end
local function currentEntry()
    if active then return active.composing and active.composition or active.selected end
end
local function resize()
    local entry = currentEntry()
    local composing = entry and entry.own or false
    p.setComposeMode(composing)
    local expandedHeight = entry and p.height or p.emptyHeight
    if composing then expandedHeight = p.composeHeight end
    panel:SetHeight(collapsed and 34 or expandedHeight)
    show(p.form, entry)
    show(p.emptyTitle, not entry)
end
local function setCollapsed(value)
    collapsed = value
    if collapsed then clearFocus(); history:Hide() end
    show(p.body, not collapsed)
    resize()
    p.minimize:SetText(collapsed and "+" or "–")
end

local function displayRequest(entry)
    return entry and (entry.reviewRequest or entry.request)
end
local function displayPacket(entry)
    local req = displayRequest(entry)
    if req and req.shareHistory == active.share then return req.packet end
end
local function resultTexts(entry)
    return entry and (entry.request and entry.request.texts or entry.expiredTexts)
end
local function renderReply(entry, texts)
    local answer = entry and (entry.edited or (texts and texts[2])) or ""
    local translated
    if texts and answer == texts[2] then translated = texts[3] end
    if entry and answer == entry.reviewedText then translated = entry.reviewedTranslation end
    fill(reply, answer)
    fill(replyTranslation, translated)
    local hasAnswer = A.codec.hasText(answer)
    enable(p.send, hasAnswer)
    show(p.review, hasAnswer and not translated)
end

local function compositionButtons(entry)
    local text = translation:GetText()
    enable(p.send, resultTexts(entry) and A.codec.hasText(text))
    show(p.writeNext, entry.turn and entry.insertText == text and entry.nextPart == 1)
end

local function render()
    local entry = currentEntry()
    local row = entry and entry.row
    local texts = resultTexts(entry)
    resize()
    fill(technical, displayPacket(entry))
    if entry and entry.own then
        p.caption:SetText("Своё сообщение")
        fill(source, entry.body)
        fill(translation, entry.edited or (texts and texts[1]))
        fill(reply)
        fill(replyTranslation)
        p.review:Hide()
        compositionButtons(entry)
    else
        p.caption:SetText(row and A.literal(row.author .. "  [" .. row.channel .. "]") or "")
        fill(source, row and row.text)
        fill(translation, texts and texts[1])
        renderReply(entry, texts)
        p.writeNext:Hide()
    end
    for _, button in ipairs(p.actions) do
        enable(button, entry and (not entry.own or (button.op == "draft" and A.codec.hasText(entry.body))))
        if entry and entry.request and button.op == entry.request.op then button:LockHighlight()
        else button:UnlockHighlight() end
    end
    p.share:SetChecked(active and active.share or false)
    local first = active and (1 + #tabs * math.floor((active.number - 1) / #tabs)) or 1
    local visibleTabs = 0
    for i, button in ipairs(tabs) do
        local session = sessions[first + i - 1]
        button.session = session
        if session then
            button:SetText("Сеанс " .. session.number)
            visibleTabs = visibleTabs + 1
            show(button.mark, session == active)
            if session == active then button.label:SetTextColor(1, 0.82, 0.36)
            else button.label:SetTextColor(0.84, 0.83, 0.80) end
            button:Show()
        else button:Hide() end
    end
    p.placeAdd(visibleTabs)
    show(p.back, first > 1)
    show(p.forward, first + #tabs <= #sessions)
    renderHistory()
end

local emptyHint = "Нажмите карандаш справа от реплики или выберите «Своя реплика»."
local copyHint = "Ctrl+C копирует запрос. После сигнала нажмите Ctrl+V в поле «Запрос»."
local function nextStep(entry)
    if not entry then return emptyHint end
    local req = displayRequest(entry)
    if req and req.shareHistory ~= active.share then return "Настройка истории изменилась. Выберите действие для нового запроса." end
    if req and not req.texts then return copyHint end
    if entry.own then
        if resultTexts(entry) then return "Проверьте перевод перед вставкой в чат." end
        return "Введите свой текст и нажмите «Перевести»."
    end
    if A.codec.hasText(reply:GetText()) then return "Проверьте ответ перед вставкой в чат." end
    if A.codec.hasText(translation:GetText()) then return "Перевод готов. Его можно выделить и скопировать." end
    return "Выберите действие для этой реплики."
end
local function showSelection()
    render()
    local entry = currentEntry()
    local req = displayRequest(entry)
    if req and not req.texts and technical:GetText() ~= "" then p.selectAll(technical)
    elseif entry and entry.own and not resultTexts(entry) then source:SetFocus() end
    status:SetText(nextStep(entry))
end
local function activate(session)
    clearFocus()
    active = session
    showSelection()
end
local function newSession()
    local session = A.newConversation(ForeverAIRPDB and ForeverAIRPDB.shareHistory == true)
    session.number = #sessions + 1
    sessions[session.number] = session
    activate(session)
end

p.back:SetScript("OnClick", function() activate(sessions[tabs[1].session.number - 1]) end)
p.forward:SetScript("OnClick", function() activate(sessions[tabs[1].session.number + #tabs]) end)
for _, tab in ipairs(tabs) do
    tab:SetScript("OnClick", function(self) if self.session ~= active then activate(self.session) end end)
end
p.add:SetScript("OnClick", newSession)
p.composeToggle:SetScript("OnClick", function()
    clearFocus()
    active.composing = not active.composing
    showSelection()
end)
p.writeNext:SetScript("OnClick", function()
    clearFocus()
    active.composition = A.newComposition()
    showSelection()
end)
tooltip(p.add, "Новый сеанс")
tooltip(p.back, "Предыдущие сеансы")
tooltip(p.forward, "Следующие сеансы")
p.history:SetScript("OnClick", function()
    if collapsed then setCollapsed(false) end
    if history:IsShown() then history:Hide() else history:Show(); renderHistory() end
end)
p.minimize:SetScript("OnClick", function() setCollapsed(not collapsed) end)
tooltip(p.minimize, "Свернуть или развернуть окно перевода")

local function prepare(op, keepEdit)
    local entry = currentEntry()
    if not entry then status:SetText("Сначала выберите реплику."); return end
    local review = op == "translate_reply"
    local previous = resultTexts(entry)
    local body = entry.own and entry.body or (review and reply:GetText() or nil)
    local req, err = A.prepareRequest(op, entry.row, body, true, active)
    if review then
        entry.reviewRequest = req
        if req and req.texts then entry.reviewedText, entry.reviewedTranslation = req.body, req.texts[1] end
    else
        if req ~= entry.request and not keepEdit and not entry.own then
            entry.edited, entry.reviewedText, entry.reviewedTranslation = nil, nil, nil
            previous = nil
        end
        entry.request, entry.expiredTexts, entry.reviewRequest = req, previous, nil
        if req and req.texts and req.texts[2] then entry.suggested, entry.suggestedBy = req.texts[2], req.character end
    end
    if not req then render(); status:SetText(err); return end
    req.panelEntry, req.fromPanel = entry, true
    entry.player = req.character
    render()
    p.selectAll(technical)
    local coverage = active.share and req.historyCount < req.historyTotal
    status:SetText(coverage and ("В запрос вошло " .. req.historyCount .. " из " .. req.historyTotal
                                 .. " реплик истории. Ctrl+C для запроса, Ctrl+V после сигнала.") or copyHint)
end
for _, button in ipairs(p.actions) do
    button:SetScript("OnClick", function(self) prepare(self.op) end)
end
p.review:SetScript("OnClick", function() prepare("translate_reply") end)
tooltip(p.review, "Получить перевод текущего текста поля «Ответ».")
tooltip(technical, "Запрос с метаданными. Скопируйте его с помощью Ctrl+C, после сигнала вставьте результат с помощью Ctrl+V.")
tooltip(p.share, "Включать предыдущие реплики этого сеанса в запрос. " .. historyTip)
p.share:SetScript("OnClick", function(self)
    active.share = not not self:GetChecked()
    local req = displayRequest(currentEntry())
    if req then prepare(req.op, true) end
end)
p.send:SetScript("OnClick", function()
    local entry = currentEntry()
    if not entry then return end
    local text = (entry.own and translation or reply):GetText()
    local who = A.characterName()
    if not who then status:SetText("Имя персонажа пока недоступно."); return end
    local part = entry.insertText == text and entry.nextPart or 1
    local count, err = A.insertReplyPart(text, part, entry.own)
    if not count then status:SetText(err); return end
    entry.insertText, entry.nextPart = text, part % count + 1
    if entry.own then
        A.recordComposition(active, who, text)
        compositionButtons(entry)
    else
        entry.accepted, entry.acceptedBy = text, who
    end
    renderHistory()
    if count > 1 then
        status:SetText("В поле чата часть " .. part .. " из " .. count .. ". Нажмите Enter."
                       .. (part < count and " Затем вставьте следующую часть." or ""))
    else status:SetText((entry.own and "Перевод" or "Ответ") .. " в поле чата. Проверьте канал и нажмите Enter.") end
end)
tooltip(p.send, function()
    if active and active.composing then return "Вставить перевод в поле чата. В истории сохранится текст на момент вставки." end
    return "Вставить текущий ответ в поле чата. " .. historyTip
end)

function A.refreshTranslation(req)
    local entry = req.panelEntry
    if not entry then return end
    if entry.reviewRequest == req then
        entry.reviewedText, entry.reviewedTranslation = req.body, req.texts[1]
    elseif entry.request == req then
        if req.texts[2] then entry.suggested, entry.suggestedBy = req.texts[2], req.character end
    else return end
    if currentEntry() == entry then
        render()
        status:SetText(nextStep(entry))
    else renderHistory() end
end

function A.expireTranslation(req)
    local entry = req.panelEntry
    if entry.reviewRequest == req then entry.reviewRequest = nil
    elseif entry.request == req then entry.expiredTexts, entry.request = resultTexts(entry), nil
    else return end
    if currentEntry() == entry then
        render()
        status:SetText("Чтобы повторить запрос, снова выберите действие.")
    end
end

local function pasted(field, userInput)
    if not userInput then return end
    local entry = currentEntry()
    local packet = field:GetText()
    if entry and entry.own and field == source and packet:sub(1, 8) ~= "FARP2;R," then
        if entry.body ~= packet then
            if entry.request or entry.expiredTexts or entry.turn then
                -- A pending result still belongs to the text that was submitted.
                active.composition = A.newComposition(packet)
                render()
            else
                entry.body = packet
                enable(p.actions[1], A.codec.hasText(packet))
            end
        end
        status:SetText(nextStep(active.composition))
        return
    end
    local marked = packet:sub(1, 6) == "FARP2;" or packet:sub(1, 6) == "FARP1;"
    if entry and entry.own and field == translation and not marked then
        if resultTexts(entry) then
            entry.edited = packet
            compositionButtons(entry)
            status:SetText(nextStep(entry))
        else
            fill(translation)
            status:SetText("Сначала переведите текст из поля «Ваш текст».")
        end
        return
    end
    if field == reply and entry and not entry.own and not marked then
        entry.edited = packet
        if entry.reviewRequest and entry.reviewRequest.body ~= packet then
            entry.reviewRequest = nil
            fill(technical, displayPacket(entry))
        end
        renderReply(entry, resultTexts(entry))
        status:SetText(p.review:IsShown() and "Чтобы проверить смысл правки, нажмите «Перевести ответ»." or nextStep(entry))
        return
    end
    if not marked then
        render()
        field:HighlightText()
        status:SetText(entry and entry.own and copyHint
                       or "Здесь можно копировать текст или вставить готовый результат. Для правок выберите поле «Ответ».")
        return
    end
    local count, err, req = A.receivePacket(packet, false)
    if count and req and entry and displayRequest(entry) == req then
        local target = req.op == "translate_reply" and replyTranslation or (req.texts[2] and reply or translation)
        p.selectAll(target)
        status:SetText(nextStep(entry))
    else
        render()
        field:HighlightText()
        status:SetText(count and "Результат сохранён для своей реплики и сеанса." or err)
    end
end
for _, field in ipairs(fields) do field:SetScript("OnTextChanged", pasted) end

function A.openTranslation()
    panel:Show()
    if not active then newSession() end
    if collapsed then setCollapsed(false) end
end
function A.hideTranslation()
    hiding = true
    panel:Hide()
    hiding = false
end
function A.selectLine(row)
    A.openTranslation()
    clearFocus()
    A.selectConversationLine(active, row)
    showSelection()
end
function A.expiredLine()
    A.openTranslation()
    status:SetText("Эта реплика уже выбыла из журнала. Выберите другую строку чата.")
end
function A.focusResult()
    if not currentEntry() then A.openResultTransfer(); return end
    A.openTranslation()
    p.selectAll(translation)
    status:SetText("Вставьте результат из ассистента (Ctrl+V).")
end
function A.exportTranslation()
    A.openTranslation()
    if active.composing then
        clearFocus()
        active.composing = false
        showSelection()
    end
    if not active.selected and #A.journal > 0 then A.selectLine(A.journal[#A.journal]) end
    prepare("translate")
end

panel:SetScript("OnShow", function()
    if not active then newSession() end
    A.syncPanelVisibility()
end)
panel:SetScript("OnHide", function()
    clearFocus()
    history:Hide()
    if not hiding then active = nil end
    A.syncPanelVisibility()
end)
render()
