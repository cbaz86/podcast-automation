# SEO Title Generator - to be integrated into podcast_pipeline.py

PROMPT_SEO_TITLE = """Based on this TL;DR summary, generate an SEO-optimized title.

TL;DR:
{tldr}

RULES:
1. Extract the 2-3 most searchable/interesting topics mentioned
2. Put the TOPICS FIRST, date LAST
3. Use pipes (|) to separate topics from the show name
4. Keep under 60 characters if possible (Google truncates longer titles)
5. NO emojis in the title
6. Include "Matt and Bob" at the end with the date

EXAMPLES:
- "Carlos Mencia Tax Arrest, TSA Ranch Ban | Matt and Bob June 19, 2026"
- "Tom Petty 50th Anniversary, Rolling Stones Album | Matt and Bob June 18, 2026"
- "Bob's Late, Sunscreen Conspiracies | Matt and Bob June 17, 2026"

OUTPUT: Just the title, nothing else.
"""

def generate_seo_title(tldr: str, episode_date: str) -> str:
    """Generate SEO-optimized title from TL;DR."""
    from datetime import datetime
    
    # Parse date for formatting
    try:
        dt = datetime.strptime(episode_date, "%m-%d-%y")
        formatted_date = dt.strftime("%B %d, %Y")  # "June 19, 2026"
    except:
        formatted_date = episode_date
    
    prompt = PROMPT_SEO_TITLE.format(tldr=tldr)
    
    # This will use the existing query_claude function
    title = query_claude(prompt)
    
    # Clean up any extra whitespace or quotes
    title = title.strip().strip('"').strip("'")
    
    return title
