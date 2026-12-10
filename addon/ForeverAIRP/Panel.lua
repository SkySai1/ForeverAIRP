local _, A = ...
local L = A.L
local ui, p = A.ui, A.translationUI
local panel, status = p.panel, p.status
local source, technical, translation, reply = p.source, p.technical, p.translation, p.reply
local replyTranslation = p.replyTranslation
local fields = {source, technical, translation, reply, replyTranslation}

local sessions, nextNumber = {}, 1
local active, activeIndex
local collapsed, hiding = false, false
local deleteDialog = "FOREVERAIRP_DELETE_SESSION"
local historyTip = L("History saves the AI reply. Insert into chat replaces it with the current text in the Reply field.")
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

local history = ui.window("ForeverAIRPConversationHistory", L("Conversation history"), 410, 294, 245, 50)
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
    historyTitle:SetText(L("Session ") .. active.number)
    lines:Clear()
    lines:SetMaxLines(math.max(10, #active.entries * 2 + 1))
    for _, entry in ipairs(active.entries) do
        local row, speaker = entry.row, entry.row.author
        if row.channel == "WHISPER_OUT" then
            speaker = (entry.player or A.characterName() or L("You")) .. " → " .. speaker
        end
        lines:AddMessage(A.literal(speaker .. " · " .. row.text))
        local answer = entry.accepted or entry.suggested
        if answer then
            lines:AddMessage(A.literal((entry.acceptedBy or entry.suggestedBy) .. " · " .. answer), 0.72, 0.88, 1)
        end
    end
    if #active.entries == 0 then lines:AddMessage(L("No messages in this session yet.")) end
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
local function setCollapsed(value)
    collapsed = value
    if collapsed then clearFocus(); history:Hide(); StaticPopup_Hide(deleteDialog) end
    show(p.body, not collapsed)
    panel:SetHeight(collapsed and 34 or p.height)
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

local function updateActions(entry)
    local ready = entry and (not entry.own or A.codec.hasText(entry.body))
    for _, button in ipairs(p.actions) do
        enable(button, ready and button:IsShown())
        if entry and entry.request and button.op == entry.request.op then button:LockHighlight()
        else button:UnlockHighlight() end
    end
end

local function render()
    local entry = currentEntry()
    local row = entry and entry.row
    local texts = resultTexts(entry)
    p.setComposeMode(entry and entry.own or false)
    show(p.form, entry)
    show(p.emptyTitle, not entry)
    fill(technical, displayPacket(entry))
    if entry and entry.own then
        p.caption:SetText("")
        fill(source, entry.body)
        fill(translation, texts and (entry.edits[entry.op] or texts[1]))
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
    updateActions(entry)
    p.share:SetChecked(active and active.share or false)
    local first = activeIndex and (1 + #tabs * math.floor((activeIndex - 1) / #tabs)) or 1
    local visibleTabs = 0
    for i, button in ipairs(tabs) do
        button.index = first + i - 1
        local session = sessions[button.index]
        if session then
            button:SetText(L("Session ") .. session.number)
            visibleTabs = visibleTabs + 1
            p.markSelected(button, session == active)
            button:Show()
        else button:Hide() end
    end
    p.placeAdd(visibleTabs)
    show(p.back, first > 1)
    show(p.forward, first + #tabs <= #sessions)
    renderHistory()
end

local emptyHint = L("Click the pencil beside a chat line or choose My message.")
local copyHint = L("Ctrl+C copies the request. After the sound, press Ctrl+V in Request.")
local function nextStep(entry)
    if not entry then return emptyHint end
    local req = displayRequest(entry)
    if req and req.shareHistory ~= active.share then return L("History setting changed. Choose an action to create a new request.") end
    if req and not req.texts then return copyHint end
    if entry.own then
        if resultTexts(entry) then return L("Review the translation before inserting it into chat.") end
        return L("Enter your text and choose Translate or Translate RP.")
    end
    if A.codec.hasText(reply:GetText()) then return L("Review the reply before inserting it into chat.") end
    if A.codec.hasText(translation:GetText()) then return L("Translation ready. Select and copy the text.") end
    return L("Choose an action for this message.")
end
local function showSelection()
    render()
    local entry = currentEntry()
    local req = displayRequest(entry)
    if req and not req.texts and technical:GetText() ~= "" then p.selectAll(technical)
    elseif entry and entry.own and not resultTexts(entry) then source:SetFocus() end
    status:SetText(nextStep(entry))
end
local function activate(index)
    StaticPopup_Hide(deleteDialog)
    clearFocus()
    activeIndex, active = index, sessions[index]
    showSelection()
end
local function newSession()
    local session = A.newConversation(ForeverAIRPDB and ForeverAIRPDB.shareHistory == true)
    session.number = nextNumber
    nextNumber = nextNumber + 1
    sessions[#sessions + 1] = session
    activate(#sessions)
end

p.back:SetScript("OnClick", function() activate(tabs[1].index - 1) end)
p.forward:SetScript("OnClick", function() activate(tabs[1].index + #tabs) end)
for _, tab in ipairs(tabs) do
    tab:SetScript("OnClick", function(self) if self.index ~= activeIndex then activate(self.index) end end)
end
p.add:SetScript("OnClick", newSession)
StaticPopupDialogs[deleteDialog] = {
    text = L("Delete session %s along with its history and draft?"),
    button1 = L("Delete"), button2 = L("Cancel deletion"), timeout = 0, whileDead = true, hideOnEscape = true,
    OnAccept = function(_, sessionID)
        if not active or active.id ~= sessionID then return end
        A.discardSessionRequests(sessionID)
        table.remove(sessions, activeIndex)
        if #sessions == 0 then newSession() else activate(math.min(activeIndex, #sessions)) end
    end,
}
p.delete:SetScript("OnClick", function()
    if not StaticPopup_Show(deleteDialog, active.number, nil, active.id) then
        status:SetText(L("Confirmation is unavailable. Try deleting again."))
    end
end)
local function setMode(composing)
    if not active or active.composing == composing then return end
    clearFocus()
    active.composing = composing
    showSelection()
end
p.chatMode:SetScript("OnClick", function() setMode(false) end)
p.ownMode:SetScript("OnClick", function() setMode(true) end)
p.writeNext:SetScript("OnClick", function()
    clearFocus()
    active.composition = A.newComposition()
    showSelection()
end)
tooltip(p.add, L("New session"))
tooltip(p.back, L("Previous sessions"))
tooltip(p.forward, L("Next sessions"))
tooltip(p.chatMode, L("Translate a selected chat message or prepare a reply."))
tooltip(p.ownMode, L("Write a message and translate it for game chat."))
p.history:SetScript("OnClick", function()
    if collapsed then setCollapsed(false) end
    if history:IsShown() then history:Hide() else history:Show(); renderHistory() end
end)
p.minimize:SetScript("OnClick", function() setCollapsed(not collapsed) end)
tooltip(p.minimize, L("Collapse or expand the translation window"))

local function prepare(op, keepEdit)
    local entry = currentEntry()
    if not entry then status:SetText(L("Choose a message first.")); return end
    local review = op == "translate_reply"
    local previous = resultTexts(entry)
    local body = entry.own and entry.body or (review and reply:GetText() or nil)
    local req, err = A.prepareRequest(op, entry.row, body, true, active)
    if review then
        entry.reviewRequest = req
        if req and req.texts then entry.reviewedText, entry.reviewedTranslation = req.body, req.texts[1] end
    else
        if entry.own then
            if entry.op ~= op then previous = nil end
            entry.op = op
        elseif req ~= entry.request and not keepEdit then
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
    status:SetText(coverage and string.format(L("Included %d of %d history entries. Ctrl+C to copy, Ctrl+V after the sound."),
                                             req.historyCount, req.historyTotal) or copyHint)
end
for _, button in ipairs(p.actions) do
    button:SetScript("OnClick", function(self) prepare(self.op) end)
end
p.review:SetScript("OnClick", function() prepare("translate_reply") end)
tooltip(p.review, L("Translate the current text in the Reply field."))
tooltip(technical, L("Request with metadata. Copy it with Ctrl+C and paste the result with Ctrl+V after the sound."))
tooltip(p.share, L("Include earlier messages from this session in the request. ") .. historyTip)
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
    if not who then status:SetText(L("Character name unavailable.")); return end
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
        status:SetText(string.format(L("Chat contains part %d of %d. Press Enter."), part, count)
                       .. (part < count and L(" Then insert the next part.") or ""))
    else status:SetText(entry.own and L("Translation inserted. Check the channel and press Enter.")
                         or L("Reply inserted. Check the channel and press Enter.")) end
end)
tooltip(p.send, function()
    if active and active.composing then return L("Insert the translation into chat. History saves the text as inserted.") end
    return L("Insert the current reply into chat. ") .. historyTip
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
        status:SetText(L("To retry, choose the action again."))
    end
end

local function pasted(field, userInput)
    if not userInput then return end
    local entry = currentEntry()
    local packet = field:GetText()
    if entry and entry.own and field == source and packet:sub(1, 8) ~= "FARP2;R," then
        if entry.body ~= packet then
            if entry.op then
                -- A pending result still belongs to the text that was submitted.
                active.composition = A.newComposition(packet)
                render()
            else
                entry.body = packet
                updateActions(entry)
            end
        end
        status:SetText(nextStep(active.composition))
        return
    end
    local marked = packet:sub(1, 6) == "FARP2;" or packet:sub(1, 6) == "FARP1;"
    if entry and entry.own and field == translation and not marked then
        if resultTexts(entry) then
            entry.edits[entry.op] = packet
            compositionButtons(entry)
            status:SetText(nextStep(entry))
        else
            fill(translation)
            status:SetText(L("Translate the text in Your text first."))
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
        status:SetText(p.review:IsShown() and L("To check your edits, choose Translate reply.") or nextStep(entry))
        return
    end
    if not marked then
        render()
        field:HighlightText()
        status:SetText(entry and entry.own and copyHint
                       or L("Copy the text here or paste a result. Edit the reply in the Reply field."))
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
        status:SetText(count and L("Result saved for its message and session.") or err)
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
    status:SetText(L("This message has left the journal. Choose another chat line."))
end
function A.focusResult()
    if not currentEntry() then A.openResultTransfer(); return end
    A.openTranslation()
    p.selectAll(translation)
    status:SetText(L("Paste the assistant's result (Ctrl+V)."))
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
    StaticPopup_Hide(deleteDialog)
    if not hiding then active, activeIndex = nil, nil end
    A.syncPanelVisibility()
end)
render()
