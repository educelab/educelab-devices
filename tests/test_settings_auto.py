"""`AUTO`: a value some settings accept, meaning the library chooses."""

import copy
import pickle

import pytest

from educelab.devices.settings import AUTO, Setting

RATE = Setting("frame_rate", 5.0, minimum=1.0, maximum=30.0, accepts_auto=True)


def test_auto_is_one_value_that_survives_copies():
    assert copy.deepcopy(AUTO) is AUTO
    assert pickle.loads(pickle.dumps(AUTO)) is AUTO
    assert repr(AUTO) == "AUTO"


def test_a_setting_that_accepts_auto_takes_it_and_numbers():
    assert RATE.validate(AUTO) is AUTO
    assert RATE.validate(10) == 10.0


def test_a_setting_reading_auto_still_takes_numbers_in_range():
    auto = Setting("frame_rate", AUTO, minimum=1.0, maximum=30.0, accepts_auto=True)
    assert auto.validate(10) == 10.0
    assert auto.nearest(50.0) == 30.0
    with pytest.raises(ValueError, match="above"):
        auto.validate(50.0)


def test_other_settings_refuse_auto():
    with pytest.raises(ValueError, match="AUTO"):
        Setting("exposure_time", 0.01, 0.0, 1.0).validate(AUTO)
    with pytest.raises(ValueError, match="AUTO"):
        Setting("mode", "a", choices=("a", "b")).validate(AUTO)
