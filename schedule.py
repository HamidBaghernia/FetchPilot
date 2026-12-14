"""Weekly local-time download windows, with overnight windows owned by start day."""
from datetime import datetime
import re

DAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
DEFAULTS = dict(schedule_enabled=False, schedule_start='01:00', schedule_end='07:00',
                schedule_days='0,1,2,3,4,5,6', schedule_hold=False)

def minutes(value):
    if not isinstance(value, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value):
        raise ValueError('Use 24-hour HH:MM, e.g. 01:00 or 23:30.')
    h, m = map(int, value.split(':'))
    return h*60+m

def validate(settings):
    start, end = minutes(settings['schedule_start']), minutes(settings['schedule_end'])
    try: days = {int(x) for x in settings['schedule_days'].split(',') if x}
    except (ValueError, AttributeError): raise ValueError('Invalid weekdays.') from None
    if not days <= set(range(7)): raise ValueError('Invalid weekdays.')
    if settings['schedule_enabled'] and not days: raise ValueError('Select at least one weekday.')
    if settings['schedule_enabled'] and start == end: raise ValueError('Start and end must differ. Disable the schedule for unrestricted downloads.')
    return start, end, days

def in_window(settings, now=None):
    if not settings.get('schedule_enabled', False): return True
    start, end, days = validate(settings)
    now = datetime.now() if now is None else now
    minute, day = now.hour*60+now.minute, now.weekday()
    if start < end: return day in days and start <= minute < end
    return (day in days and minute >= start) or ((day-1)%7 in days and minute < end)
