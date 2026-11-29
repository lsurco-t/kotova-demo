"""All tunable business numbers in one place."""

# Weekly hour limit used when a cleaner has no personal limit (full-time in Finland).
DEFAULT_MAX_WEEKLY_HOURS = 37.5

# Ranking score weights (higher score = better replacement).
POINTS_WORKED_AT_SITE = 3
POINTS_HAS_SKILL = 3
POINTS_SAME_AREA = 2
POINTS_LOW_HOURS = 2
POINTS_MEDIUM_HOURS = 1

# Weekly load after the shift, as a share of the cleaner's max hours.
LOW_LOAD_RATIO = 0.5     # at or below -> POINTS_LOW_HOURS
MEDIUM_LOAD_RATIO = 0.8  # at or below -> POINTS_MEDIUM_HOURS

# A shift with no check-in this many minutes after start is flagged late.
LATE_CHECKIN_MINUTES = 15

# An offer still waiting for an answer this many minutes after the shift's start is flagged overdue
# (the same grace as a late check-in).
MISSING_ANSWER_MINUTES = 15

# Shift times are Finnish local time.
TIMEZONE = "Europe/Helsinki"

# How many log entries the front page shows.
LOG_ENTRIES_SHOWN = 20

# Moving a shift nobody can take: try start times in this window, in steps.
SHIFT_DAY_START_HOUR = 5     # earliest start 05:00
SHIFT_DAY_END_HOUR = 22      # latest end 22:00
TIME_SLOT_STEP_MINUTES = 30
MAX_TIME_SUGGESTIONS = 3     # each with a different cleaner
MIN_NOTICE_MINUTES = 60      # a moved shift starts at least this long after "now" (time to get there)

# The demo data covers this many calendar weeks, starting from this week's Monday.
DEMO_WEEKS = 2
