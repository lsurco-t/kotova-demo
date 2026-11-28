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

# Shift times are Finnish local time.
TIMEZONE = "Europe/Helsinki"

# How many log entries the front page shows.
LOG_ENTRIES_SHOWN = 20
