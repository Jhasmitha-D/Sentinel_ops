"""Messages the server itself writes into a chat, in every supported language."""

_TEXTS = {
    "blocked": {
        "en": "Request blocked by the security check. Please rephrase your question.",
        "hi": "सुरक्षा जाँच ने यह अनुरोध रोक दिया है। कृपया अपना प्रश्न दूसरे शब्दों में लिखें।",
        "ta": "பாதுகாப்புச் சரிபார்ப்பு இந்தக் கோரிக்கையைத் தடுத்தது. உங்கள் கேள்வியை வேறு சொற்களில் எழுதவும்.",
    },
    "forbidden": {
        "en": "Sorry, your role does not have access to this kind of request. Please ask an Analyst or Admin.",
        "hi": "क्षमा करें, आपकी भूमिका को इस तरह के अनुरोध की अनुमति नहीं है। कृपया किसी विश्लेषक या एडमिन से पूछें।",
        "ta": "மன்னிக்கவும், உங்கள் பொறுப்புக்கு இவ்வகைக் கோரிக்கைக்கான அனுமதி இல்லை. ஒரு பகுப்பாய்வாளர் அல்லது நிர்வாகியைக் கேளுங்கள்.",
    },
    "nothing_found": {
        "en": "No relevant document was found for this question.",
        "hi": "इस प्रश्न के लिए कोई संबंधित दस्तावेज़ नहीं मिला।",
        "ta": "இந்தக் கேள்விக்குத் தொடர்புடைய ஆவணம் எதுவும் கிடைக்கவில்லை.",
    },
    "incomplete": {
        "en": "The answer could not be completed. Please ask a more specific question.",
        "hi": "उत्तर पूरा नहीं हो सका। कृपया अधिक स्पष्ट प्रश्न पूछें।",
        "ta": "பதிலை நிறைவு செய்ய முடியவில்லை. இன்னும் குறிப்பான கேள்வியைக் கேளுங்கள்.",
    },
    "confirm": {
        "en": "Nothing has been reported yet. Press the Confirm button to report this incident.",
        "hi": "अभी तक कुछ भी रिपोर्ट नहीं किया गया है। इस घटना की रिपोर्ट करने के लिए पुष्टि बटन दबाएँ।",
        "ta": "இன்னும் எதுவும் புகாரளிக்கப்படவில்லை. இந்தச் சம்பவத்தைப் புகாரளிக்க உறுதிப்படுத்து பொத்தானை அழுத்தவும்.",
    },
    "error": {
        "en": "Something went wrong. Please try again later.",
        "hi": "कुछ गड़बड़ हो गई। कृपया बाद में पुनः प्रयास करें।",
        "ta": "ஏதோ தவறு ஏற்பட்டது. பின்னர் மீண்டும் முயலவும்.",
    },
    "provider_quota": {
        "en": "The AI provider's quota is used up for now. Please try again later.",
        "hi": "AI सेवा का कोटा अभी समाप्त हो गया है। कृपया बाद में पुनः प्रयास करें।",
        "ta": "AI சேவையின் ஒதுக்கீடு தற்போது தீர்ந்துவிட்டது. பின்னர் மீண்டும் முயலவும்.",
    },
    "provider_error": {
        "en": "The AI service is not available right now. Please try again later.",
        "hi": "AI सेवा अभी उपलब्ध नहीं है। कृपया बाद में पुनः प्रयास करें।",
        "ta": "AI சேவை தற்போது கிடைக்கவில்லை. பின்னர் மீண்டும் முயலவும்.",
    },
    "not_ready": {
        "en": "AI features are not set up yet. Please contact your organisation Admin.",
        "hi": "AI सुविधाएँ अभी सेट नहीं की गई हैं। कृपया अपने संगठन के एडमिन से संपर्क करें।",
        "ta": "AI வசதிகள் இன்னும் அமைக்கப்படவில்லை. உங்கள் நிறுவன நிர்வாகியைத் தொடர்புகொள்ளவும்.",
    },
    "limit_daily": {
        "en": "Your department's daily AI spending limit is reached. It resets at midnight.",
        "hi": "आपके विभाग की दैनिक AI खर्च सीमा पूरी हो गई है। यह आधी रात को फिर से शुरू होगी।",
        "ta": "உங்கள் துறையின் தினசரி AI செலவு வரம்பு எட்டப்பட்டது. இது நள்ளிரவில் மீட்டமைக்கப்படும்.",
    },
    "limit_organisation": {
        "en": "Your organisation's monthly AI spending cap is reached. Please contact your Admin.",
        "hi": "आपके संगठन की मासिक AI खर्च सीमा पूरी हो गई है। कृपया अपने एडमिन से संपर्क करें।",
        "ta": "உங்கள் நிறுவனத்தின் மாதாந்திர AI செலவு வரம்பு எட்டப்பட்டது. உங்கள் நிர்வாகியைத் தொடர்புகொள்ளவும்.",
    },
    "limit_platform": {
        "en": "The platform's monthly AI spending cap is reached. Please try again next month or contact your Admin.",
        "hi": "प्लेटफ़ॉर्म की मासिक AI खर्च सीमा पूरी हो गई है। कृपया अगले महीने पुनः प्रयास करें या अपने एडमिन से संपर्क करें।",
        "ta": "தளத்தின் மாதாந்திர AI செலவு வரம்பு எட்டப்பட்டது. அடுத்த மாதம் முயலவும் அல்லது நிர்வாகியைத் தொடர்புகொள்ளவும்.",
    },
}


def message(key: str, language: str) -> str:
    return _TEXTS[key].get(language, _TEXTS[key]["en"])
