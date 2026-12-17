"""ACCEPT: where its value can come from, and what the date and the time
look like.  Shared by the search (witgen.py) and the solver (solve.py)."""
import time

# function of the runtime -> (source, as an event has it; the argument
# that gets the value)
CALLS = {
    "cob_accept": ("CONSOLE", 0), "cob_accept_date": ("DATE", 0),
    "cob_accept_date_yyyymmdd": ("DATE YYYYMMDD", 0),
    "cob_accept_day": ("DAY", 0), "cob_accept_day_yyyyddd": ("DAY YYYYDDD", 0),
    "cob_accept_day_of_week": ("DAY-OF-WEEK", 0), "cob_accept_time": ("TIME", 0),
    "cob_accept_microsecond_time": ("MICROSECOND-TIME", 0),
    "cob_accept_command_line": ("COMMAND-LINE", 0),
    "cob_accept_environment": ("ENVIRONMENT", 0),
    "cob_get_environment": ("ENVIRONMENT", 1),
    "cob_accept_arg_number": ("ARGUMENT-NUMBER", 0),
    "cob_accept_arg_value": ("ARGUMENT-VALUE", 0),
    "cob_accept_user_name": ("USER NAME", 0),
    "cob_accept_escape_key": ("ESCAPE KEY", 0),
    "cob_accept_exception_status": ("EXCEPTION STATUS", 0),
}
# sources that give a number of a certain form: what it is now, and
# others to try (the ends of a year, of a day)
CLOCK = {
    "DATE": ("%y%m%d", ("000101", "240229", "491231", "991231")),
    "DATE YYYYMMDD": ("%Y%m%d", ("20000101", "20240229", "20491231",
                                 "20991231")),
    "DAY": ("%y%j", ("00001", "24366", "49365", "99365")),
    "DAY YYYYDDD": ("%Y%j", ("2000001", "2024366", "2049365", "2099365")),
    "TIME": ("%H%M%S00", ("00000000", "11595999", "12000000", "23595999")),
    "DAY-OF-WEEK": ("%u", tuple("1234567")),
}


def now(source):
    """The digits such a source gives now"""
    return time.strftime(CLOCK[source][0])
