"""The CPU graph on the desktop: the load between two readings of ``/proc/stat``."""

from desktop import cpu


# The counters only ever grow, so load is the idle share of what was added, not of the total.
def test_the_load_is_the_share_of_the_interval_that_was_not_idle() -> None:
    assert cpu.busy_fraction((100.0, 400.0), (150.0, 600.0)) == 0.75
    assert cpu.busy_fraction((100.0, 400.0), (300.0, 600.0)) == 0.0
    assert cpu.busy_fraction((100.0, 400.0), (100.0, 600.0)) == 1.0


# Two reads within one jiffy have no interval between them; dividing by it is the crash,
# and calling it 0 % draws a dip in the graph that never happened.
def test_two_readings_with_no_time_between_them_give_no_value() -> None:
    assert cpu.busy_fraction((100.0, 400.0), (100.0, 400.0)) is None
