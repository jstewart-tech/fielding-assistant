import re
import os

files = [
    "[New]+Google+_+qual4374-0219discovervinstagram-uxrps7886_June+26,+2025_12.05",
    "Qual32601-0814-PolicyMeasurementSurvey",
    "Qual4516-0821-CAProviderCATI_2024",
    "Qual4516-1203-CBOE[RS_APAC.csv",
    "Qual2676-0524TruGreenPricingStudy_June 6, 2025_11.42.csv",
    "Qual5808-1211-Undergrads_report.xlsx",
    "Qual900-0625-LanguageScaledSurvey(Q3'25)-[B] _ ProTranslating",
    "Qual1399-0605-CBOE-Phase2_9.16.25_S1.xlsx",
    "Decision_Maker_Starline_Experiences_Concept_Testing_-_Qual4374-1028-StarlineExperiencesDecisionMaker.qsf",
    "Lead_Gen__Qual4374-0304AdsAILeadgenSolutions-UXRPS7910-LI.docx",
    "Qual900-0611-WatchMessaging(UXRPS8258)-[B]_refield_scrub.xlsx",
    "tCSAT Pilot - January 2025 _ Qual900-1217-QPCandtCSAT(2025)-[B]-ALL.csv",
    "Qual46220-1219-II-Introduction"
]

# Regex attempt
# looking for 'qual', digits, maybe hyphens/digits, then text until some separator like _Date or file extension
pattern = re.compile(r'(qual\d+[-\d]*.*?)($|[_.]| -| \d{4})', re.IGNORECASE)

# Refined pattern:
# Start with qual
# \d+
# optionally -\d+
# Then alphanumeric, hyphens, brackets, parens
# Stop at underscore or dot or space?
# Many have no separator before the 'Name' part (e.g. 0524TruGreen)
# But they usually end before a date or file extension.

# Let's try matching a broader set of chars but exclude common separators for metadata.
# \w includes alphanumeric and underscore.
# Many filenames use underscore as separator for dates.
# The project names seem to use hyphens internally sometimes.

# Try: qual followed by anything that isn't obviously a date or delimiter?
# Or just greedily match allowed chars?
# Allowed: a-z, A-Z, 0-9, -, [, ], (, )
# Stop at _ followed by Month or Number?
# Stop at .
# Stop at space?

regex = r"(qual\d+[-\d]*[a-zA-Z0-9\-\[\]\(\)'\s]+?)(?:_| - |\.\w+$|$)"

print(f"{'File':<80} | {'Match':<40}")
print("-" * 120)

for f in files:
    # normalizing to ignore case for matching, but we want to preserve case or standardise for grouping
    # The user said "not case sensitive", so we can lowercase the match for the folder name.
    
    # Using search because it might be in the middle
    m = re.search(r"(qual\d+(?:[-\d]+)?[-a-zA-Z0-9\[\]\(\)']+)", f, re.IGNORECASE)
    if m:
        # heuristic to trim trailing underscores or weird chars if any
        match_str = m.group(1).strip('-_ ')
        
        # Specific fix for "Qual900... (Q3'25)"
        # The regex [a-zA-Z0-9\[\]\(\)']+ includes parens and quotes.
        
        print(f"{f:<80} | {match_str:<40}")
    else:
        print(f"{f:<80} | {'NO MATCH':<40}")

