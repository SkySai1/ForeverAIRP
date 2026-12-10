local _, A = ...

local locale = GetLocale and GetLocale() or "enUS"
local language = locale:sub(1, 2):lower()
local supported = {en = true, ru = true, de = true, fr = true, es = true}
A.locale = supported[language] and language or "en"
A.messages = {}

function A.L(message)
    return A.messages[message] or message
end
