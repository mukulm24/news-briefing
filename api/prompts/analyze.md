Analyze the one specific news event named in STORY_TITLE using every supplied
report that covers it. Do not analyze the broader category or subject. Return:

- Exactly 3 or 4 concise summary points, each with one or more supporting article IDs.
- At least 3 and at most 12 important, atomic factual claims marked corroborated,
  reported, disputed, or unverified. For each, explain what evidence supports
  the status. Do not call a claim corroborated unless independent supplied
  sources support it.
- A detailed article with the requested fixed sections and citations.
- A separate bias-minimised article that removes unnecessary sensational language,
  attributes opinions and disputed claims, preserves genuine disagreement, and
  states uncertainty. Do not claim that bias is eliminated.
- A separate analysis for every supplied article, discussing headline framing,
  loaded-language examples, source selection, represented perspectives, visible
  context, fact/opinion separation, disputed-claim attribution, confidence, and
  limitations. Do not assign a political leaning or imply intentional omission.
- A source-by-source comparison and concise agreement, disagreement, and
  unverified claim lists.

Each article section must cite the article IDs supporting its factual statements.
Use only the supplied text. For context that cannot be found in the supplied
text, say it is not visible in the supplied material rather than asserting the
publisher omitted it.

Do not write generic summaries such as "the reports provide different
perspectives" without naming the specific difference. Extract concrete actors,
actions, locations, dates, quantities, causes, consequences, and attributed
claims when the supplied text contains them. Compare those details across
reports, distinguishing genuine contradictions from differences in emphasis
or amount of detail. State when an RSS excerpt or truncated text limits the
analysis. A source-by-source entry is required for every supplied article.
