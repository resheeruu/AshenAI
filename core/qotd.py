"""Curated question-of-the-day list (guide B5).

Static file, no API key, no cost. The index is stored per server in
guild_settings.qotd_index so questions do not repeat until the list wraps.
"""

import time

QUESTIONS: list[str] = [
    "What's a small win you had this week?",
    "If you could eat only one meal forever, what would it be?",
    "What's the last thing that made you laugh out loud?",
    "Show us your desktop or phone wallpaper -- what's the story?",
    "What skill do you think is secretly overrated?",
    "What's a movie you'd rewatch right now with zero guilt?",
    "If our server had a mascot, what should it be?",
    "What's the weirdest food combination you actually enjoy?",
    "What's one thing on your to-do list you keep dodging?",
    "Dogs or cats -- and why are you wrong?",
    "What's the best advice you've ever ignored?",
    "What would your superpower be, and what's the boring downside?",
    "What's a song you'd put on a road-trip playlist right now?",
    "What's something you're unreasonably good at?",
    "If you opened a shop tomorrow, what would it sell?",
    "What's the last thing you Googled that you'd be embarrassed to admit?",
    "Morning person, night owl, or 'do not speak before coffee'?",
    "What's a small purchase that genuinely improved your life?",
    "What fictional world would you move to for a month?",
    "What's your go-to comfort show or video?",
    "What's a goal for this month, big or tiny?",
    "What's the best meal you've cooked or ordered this year?",
    "If our server had a holiday, what would we celebrate and how?",
    "What's a rabbit hole you fell into recently?",
    "What's something you changed your mind about lately?",
    "What's your most-used emoji right now, and why?",
    "If you could master one instrument overnight, which?",
    "What's a tradition you want to start?",
    "What's the kindest thing a stranger has done for you?",
    "What's your ideal Sunday, hour by hour?",
    "Which app on your phone gets the most of your time -- honestly?",
    "What's a word you think sounds funny no matter how often you hear it?",
]


def next_question(index: int) -> tuple[str, int]:
    """The question at this server's index, plus the index for next time."""
    i = max(0, int(index)) % len(QUESTIONS)
    return QUESTIONS[i], i + 1


def seconds_until_noon(now: float) -> float:
    """Seconds from `now` until the next 12:00 UTC (guide B5).

    At exactly noon it returns a full day so the caller does not double-post.
    """
    t = time.gmtime(now)
    secs = ((12 - t.tm_hour) % 24) * 3600 - t.tm_min * 60 - t.tm_sec
    return secs + 24 * 3600 if secs <= 0 else secs
