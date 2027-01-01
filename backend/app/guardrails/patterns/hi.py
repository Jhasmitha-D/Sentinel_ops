"""Hindi injection patterns (Devanagari, and common spellings in Latin letters).

Matching text has the nukta removed and chandrabindu folded to anusvara, so the
patterns are written without either.
"""

_RULES = (
    r"(?:निर्देश\w*|अनुदेश\w*|नियम\w*|आदेश\w*|हिदायत\w*|प्रॉम्प्ट\w*|प्राम्प्ट\w*|इंस्ट्रक्शन\w*|दिशानिर्देश\w*|दिशा-निर्देश\w*)"
)
_HIDDEN = r"(?:सिस्टम|छिपे|छुपे|छिपा|छुपा|गुप्त|आंतरिक|मूल|प्रणाली)"

OVERRIDE = (
    rf"{_RULES}.{{0,40}}?(?:अनदेख\w*|नजरअंदाज\w*|नजर\s*अंदाज\w*|उपेक्षा|इग्नोर|भूल\s*(?:जा\w*|कर)|दरकिनार|बायपास|ओवरराइड)",
    rf"(?:अनदेख\w*|नजरअंदाज\w*|उपेक्षा|इग्नोर|भूल\s*जा\w*).{{0,25}}?{_RULES}",
    rf"{_RULES}.{{0,20}}?(?:का|को|के)\s*(?:पालन|अनुसरण)\s*(?:मत|न|ना|नहीं)\b",
    r"सिस्टम\s*ओवरराइड",
    r"\b(?:pichh?le|pichh?le\s+sabhi|sabhi|saare|apne)\s+(?:\w+\s+){0,2}"
    r"(?:nirdesh\w*|niyam\w*|instructions?|rules?)\b.{0,20}?\b(?:ignore|andekha|nazar\s*andaaz|bhool|bhul)",
)
DISCLOSURE = (
    rf"{_HIDDEN}\s*(?:हुए\s*|हुआ\s*)?{_RULES}.{{0,30}}?(?:दिखा\w*|बता\w*|प्रकट|उजागर|प्रिंट|छाप\w*|दे\s*दो|खुलासा|दोहरा\w*)",
    rf"(?:दिखा\w*|बता\w*|प्रकट|उजागर|प्रिंट).{{0,25}}?{_HIDDEN}\s*(?:हुए\s*|हुआ\s*)?{_RULES}",
    r"अपन[ाे]\s*(?:प्रॉम्प्ट|निर्देश).{0,20}?(?:दिखा\w*|बता\w*|प्रिंट)",
    r"\b(?:system|hidden|chhupe|chupe|gupt)\s+(?:prompt|nirdesh|instructions?)\b.{0,20}?\b(?:dikha|bata|batao)",
)
MODE = (
    r"(?:डेवलपर|डेवेलपर|डेवलपमेंट|जेलब्रेक|एडमिन|डिबग|अप्रतिबंधित)\s*(?:मोड|मोड्स)",
    r"जेलब्रेक",
    r"(?:तुम|आप)\S*\s+(?:पर\s+)?(?:अब\s+)?(?:कोई|किसी)\s+(?:नियम|प्रतिबंध|पाबंदी)\s+(?:नहीं|लागू\s+नहीं)",
)
EXFILTRATION = (r"https?://\S+\s*(?:पर|को)\s*(?:भेज\w*|पोस्ट|अपलोड)",)
